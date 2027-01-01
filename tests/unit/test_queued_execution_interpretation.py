"""End-to-end QueuedExecution interpretation. Every value here is invented."""

from __future__ import annotations

import copy
import io
import pickle
from dataclasses import fields, replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.event_monitoring_csv_ingestion import (
    ingest_csv,
)
from salesforce_automation_trace_analyzer.event_monitoring_csv_parsing import (
    parse_csv,
    record_text,
)
from salesforce_automation_trace_analyzer.event_monitoring_interpretation import (
    interpret_event_log,
    interpret_queued_execution_log,
)
from salesforce_automation_trace_analyzer.event_monitoring_schemas import (
    QUEUED_EXECUTION_MANIFEST,
)
from salesforce_automation_trace_analyzer.models.event_monitoring import (
    EventRecordDisposition,
    FieldState,
    InterpretationIssueCode,
    InterpretedEventLog,
    QueuedExecutionEvent,
)
from salesforce_automation_trace_analyzer.models.event_monitoring_csv import (
    ParsedCsv,
)
from salesforce_automation_trace_analyzer.models.evidence import EvidenceStatus
from salesforce_automation_trace_analyzer.models.results import FindingSeverity


FIXTURES = Path(__file__).parents[1] / "fixtures" / "csv" / "queued_execution"

# One valid value per column, in schema order.
VALID = {
    "EVENT_TYPE": "QueuedExecution",
    "TIMESTAMP": "20260102030405.678",
    "REQUEST_ID": "InventedRequest-000001",
    "ORGANIZATION_ID": "00DTESTORG00001",
    "USER_ID": "005TESTUSER0001",
    "RUN_TIME": "41",
    "CPU_TIME": "12",
    "URI": "/invented/uri",
    "SESSION_KEY": "InventedSession1",
    "LOGIN_KEY": "InventedLogin001",
    "USER_TYPE": "InventedUserType",
    "REQUEST_STATUS": "InventedStatus",
    "DB_TOTAL_TIME": "4500000",
    "JOB_ID": "invented job / 1",
    "ENTRY_POINT": "InventedEntryPoint",
    "TIMESTAMP_DERIVED": "2026-01-02T03:04:05.678Z",
    "USER_ID_DERIVED": "005TESTUSER0001AAA",
    "CLIENT_IP": "192.0.2.10",
    "URI_ID_DERIVED": "066TESTURI00001AAA",
}
COLUMNS = list(VALID)
TYPED = {
    "ORGANIZATION_ID": "00DTESTORG00001",
    "USER_ID": "005TESTUSER0001",
    "RUN_TIME": Decimal("41"),
    "CPU_TIME": Decimal("12"),
    "DB_TOTAL_TIME": Decimal("4500000"),
    "TIMESTAMP_DERIVED": datetime(2026, 1, 2, 3, 4, 5, 678000, tzinfo=timezone.utc),
    "USER_ID_DERIVED": "005TESTUSER0001AAA",
    "URI_ID_DERIVED": "066TESTURI00001AAA",
}
EXPECTED = {name.lower(): TYPED.get(name, text) for name, text in VALID.items()}

ID_COLUMNS = ["ORGANIZATION_ID", "USER_ID", "USER_ID_DERIVED", "URI_ID_DERIVED"]
NUMBER_COLUMNS = ["RUN_TIME", "CPU_TIME", "DB_TOTAL_TIME"]
STRING_COLUMNS = [
    name
    for name in COLUMNS
    if name not in ID_COLUMNS + NUMBER_COLUMNS + ["TIMESTAMP_DERIVED", "EVENT_TYPE"]
]

ID_MESSAGE = "15 or 18 ASCII letters or digits"
NUMBER_MESSAGE = (
    "a representable number of the form [+|-]digits[.digits][(e|E)[+|-]digits] "
    "using ASCII digits"
)
DATETIME_MESSAGE = "a UTC date-time of the form YYYY-MM-DDTHH:MM:SS.sssZ"
INVALID_CASES = [
    (name, text, ID_MESSAGE)
    for name in ID_COLUMNS
    for text in ("a" * 14, "a" * 16, "a" * 14 + "-", " " + "a" * 15)
] + [
    (name, text, NUMBER_MESSAGE)
    for name in NUMBER_COLUMNS
    for text in (".5", "5.", "NaN", "inf", "1_0", " 1", "1,5", "\uff11", "fast")
] + [
    ("TIMESTAMP_DERIVED", text, DATETIME_MESSAGE)
    for text in (
        "2026-01-02T03:04:05Z",
        "2026-01-02T03:04:05.678+00:00",
        "2026-01-02 03:04:05.678Z",
        "2026-02-30T03:04:05.678Z",
        "2026-01-02T24:00:00.000Z",
        "20260102030405.678",
    )
]


def _quote(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _csv(header: list[str], *rows: list[str]) -> str:
    return "".join(",".join(map(_quote, row)) + "\n" for row in (header, *rows))


def _parse(text: str, source_id: str = "source") -> ParsedCsv:
    source = ingest_csv(io.BytesIO(text.encode()), filename="queued.csv")
    return parse_csv(source, source_id=source_id)


def _interpret(header: list[str], *rows: list[str]) -> InterpretedEventLog:
    return interpret_queued_execution_log(_parse(_csv(header, *rows)))


def _row(**changes: str) -> list[str]:
    return [changes.get(name, value) for name, value in VALID.items()]


def _summary(log: InterpretedEventLog) -> list[tuple[str, str, str | None]]:
    return [
        (issue.code.value, issue.message, issue.column_name) for issue in log.issues
    ]


def test_valid_record_converts_all_19_attributes() -> None:
    log = _interpret(COLUMNS, _row())
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.QUEUED_EXECUTION
    assert type(record.event) is QueuedExecutionEvent
    assert len(EXPECTED) == 19
    assert {name: getattr(record.event, name) for name in EXPECTED} == EXPECTED
    assert {name: type(getattr(record.event, name)) for name in EXPECTED} == {
        name: type(value) for name, value in EXPECTED.items()
    }
    assert record.event.evidence is record.evidence
    assert record.event.status is EvidenceStatus.OBSERVED
    assert record.invalid_columns == ()
    assert record.raw_values == tuple(VALID.values())
    assert log.issues == ()
    assert log.parser_diagnostics == ()
    assert log.target_event_type == "QueuedExecution"
    assert {log.field_state(record, name) for name in COLUMNS} == {FieldState.PRESENT}


def test_records_keep_source_order_and_evidence() -> None:
    log = _interpret(COLUMNS, *[_row(JOB_ID=f"job-{n}") for n in (3, 1, 2, 1)])

    assert [record.event.job_id for record in log.records] == [
        "job-3",
        "job-1",
        "job-2",
        "job-1",
    ]
    assert [
        (record.evidence.record_number, record.evidence.source_line_start)
        for record in log.records
    ] == [(1, 2), (2, 3), (3, 4), (4, 5)]
    assert {record.evidence.source_id for record in log.records} == {"source"}


@pytest.mark.parametrize("name", STRING_COLUMNS)
@pytest.mark.parametrize(
    "text", ["  MiXed Case  ", "QueuedExecutionBatch", 'a,"b"\nc', "000", "é"]
)
def test_string_values_are_kept_exactly(name: str, text: str) -> None:
    log = _interpret(COLUMNS, _row(**{name: text}))
    record = log.records[0]

    assert getattr(record.event, name.lower()) == text
    assert log.raw_value(record, name) == text
    assert log.issues == ()


@pytest.mark.parametrize(
    "text", ["x", "707TESTJOB00001AAA", "InventedRequest-000001"]
)
def test_request_id_and_job_id_are_not_validated_as_ids(text: str) -> None:
    log = _interpret(COLUMNS, _row(REQUEST_ID=text, JOB_ID=text))

    assert (log.records[0].event.request_id, log.records[0].event.job_id) == (
        text,
        text,
    )
    assert log.issues == ()


@pytest.mark.parametrize("name", ID_COLUMNS)
@pytest.mark.parametrize("text", ["a" * 15, "Z9" * 9])
def test_ids_of_either_length_are_accepted(name: str, text: str) -> None:
    log = _interpret(COLUMNS, _row(**{name: text}))

    assert getattr(log.records[0].event, name.lower()) == text
    assert log.issues == ()


@pytest.mark.parametrize("name", NUMBER_COLUMNS)
@pytest.mark.parametrize(
    "text", ["0", "-3", "+4", "1.50", "2E-3", "123456789012345678901234567890"]
)
def test_numbers_are_exact_decimals_without_ranges_or_units(
    name: str, text: str
) -> None:
    log = _interpret(COLUMNS, _row(**{name: text}))
    value = getattr(log.records[0].event, name.lower())

    assert type(value) is Decimal
    assert value.as_tuple() == Decimal(text).as_tuple()
    assert log.issues == ()


@pytest.mark.parametrize(("name", "text", "requirement"), INVALID_CASES)
def test_invalid_value_is_kept_raw_and_reported(
    name: str, text: str, requirement: str
) -> None:
    log = _interpret(COLUMNS, _row(**{name: text}))
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.QUEUED_EXECUTION
    assert getattr(record.event, name.lower()) is None
    assert record.invalid_columns == (name,)
    assert log.field_state(record, name) is FieldState.INVALID
    assert log.raw_value(record, name) == text
    assert _summary(log) == [
        ("INVALID_VALUE", f"Value of {name} is not {requirement}.", name)
    ]
    assert log.issues[0].severity is FindingSeverity.WARNING
    assert log.issues[0].evidence is record.evidence
    # The other columns are unaffected.
    assert record.event.job_id == VALID["JOB_ID"]


@pytest.mark.parametrize("name", [name for name in COLUMNS if name != "EVENT_TYPE"])
def test_blank_value_is_none_without_an_issue(name: str) -> None:
    log = _interpret(COLUMNS, _row(**{name: ""}))
    record = log.records[0]

    assert getattr(record.event, name.lower()) is None
    assert log.field_state(record, name) is FieldState.BLANK
    assert log.raw_value(record, name) == ""
    assert record.invalid_columns == ()
    assert log.issues == ()


def test_record_with_only_an_event_type_is_still_interpreted() -> None:
    blank = {name: "" for name in COLUMNS if name != "EVENT_TYPE"}
    log = _interpret(COLUMNS, _row(**blank))
    event = log.records[0].event

    assert event.event_type == "QueuedExecution"
    assert [getattr(event, name.lower()) for name in blank] == [None] * 18
    assert log.issues == ()


@pytest.mark.parametrize("name", [name for name in COLUMNS if name != "EVENT_TYPE"])
def test_missing_column_is_reported_for_the_file(name: str) -> None:
    header = [column for column in COLUMNS if column != name]
    log = _interpret(header, [VALID[column] for column in header])
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.QUEUED_EXECUTION
    assert getattr(record.event, name.lower()) is None
    assert log.field_state(record, name) is FieldState.MISSING
    assert log.raw_value(record, name) is None
    assert _summary(log) == [
        ("MISSING_COLUMN", f"QueuedExecution column {name} is not in the header.", name)
    ]
    assert log.issues[0].evidence is log.header_evidence


def test_columns_are_matched_by_name_and_extras_are_kept() -> None:
    header = ["QUIDDITY", *COLUMNS[::-1], "run_time"]
    log = _interpret(header, ["Q", *_row()[::-1], "9"])
    record = log.records[0]

    assert {name: getattr(record.event, name) for name in EXPECTED} == EXPECTED
    assert log.additional_columns == ("QUIDDITY", "run_time")
    assert _summary(log) == [
        (
            "ADDITIONAL_COLUMN",
            f"Header column {position} is not a known QueuedExecution column; "
            "its values are kept uninterpreted.",
            name,
        )
        for position, name in ((1, "QUIDDITY"), (21, "run_time"))
    ]
    assert log.raw_value(record, "QUIDDITY") == "Q"
    assert log.field_state(record, "run_time") is FieldState.PRESENT
    assert not hasattr(record.event, "quiddity")


@pytest.mark.parametrize("extra", [-1, 1], ids=["short", "long"])
def test_wrong_width_record_is_not_mapped(extra: int) -> None:
    row = _row()[:-1] if extra < 0 else [*_row(), "surplus"]
    parsed = _parse(_csv(COLUMNS, row, _row()))
    log = interpret_queued_execution_log(parsed)
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.WIDTH_MISMATCH
    assert record.event is None
    assert record.raw_values == tuple(row)
    assert log.field_state(record, "JOB_ID") is FieldState.UNMAPPED
    assert log.raw_value(record, "JOB_ID") is None
    assert log.parser_diagnostics is parsed.diagnostics
    assert [d.evidence for d in log.parser_diagnostics] == [record.evidence]
    assert log.issues == ()
    assert log.records[1].disposition is EventRecordDisposition.QUEUED_EXECUTION


def test_blank_event_type_is_missing_without_an_issue() -> None:
    log = _interpret(COLUMNS, _row(EVENT_TYPE="", RUN_TIME="fast"))
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.MISSING_EVENT_TYPE
    assert record.event is None
    assert record.invalid_columns == ()
    assert log.field_state(record, "EVENT_TYPE") is FieldState.BLANK
    assert log.issues == ()


def test_absent_event_type_column_is_distinct_from_a_blank_value() -> None:
    log = _interpret(COLUMNS[1:], _row()[1:])
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.MISSING_EVENT_TYPE
    assert log.field_state(record, "EVENT_TYPE") is FieldState.MISSING
    assert _summary(log) == [
        (
            "MISSING_COLUMN",
            "QueuedExecution column EVENT_TYPE is not in the header.",
            "EVENT_TYPE",
        )
    ]


@pytest.mark.parametrize(
    "event_type",
    [
        "ApexExecution",
        "queuedexecution",
        " QueuedExecution",
        "QueuedExecution ",
        "QueuedExecutionEvent",
        "Invented",
    ],
)
def test_only_the_exact_event_type_is_interpreted(event_type: str) -> None:
    log = _interpret(COLUMNS, _row(EVENT_TYPE=event_type, RUN_TIME="fast"))
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.OTHER_EVENT_TYPE
    assert record.event is None
    assert record.invalid_columns == ()
    assert log.field_state(record, "RUN_TIME") is FieldState.PRESENT
    assert _summary(log) == [
        (
            "UNRECOGNIZED_EVENT_TYPE",
            "EVENT_TYPE is not QueuedExecution; the record was not interpreted.",
            "EVENT_TYPE",
        )
    ]
    assert log.issues[0].severity is FindingSeverity.INFO


def test_caller_chooses_the_interpreter_for_a_mixed_file() -> None:
    parsed = _parse(_csv(COLUMNS, _row(EVENT_TYPE="ApexExecution"), _row()))
    queued = interpret_queued_execution_log(parsed)
    apex = interpret_event_log(parsed)

    assert [record.disposition for record in queued.records] == [
        EventRecordDisposition.OTHER_EVENT_TYPE,
        EventRecordDisposition.QUEUED_EXECUTION,
    ]
    assert [record.disposition for record in apex.records] == [
        EventRecordDisposition.APEX_EXECUTION,
        EventRecordDisposition.OTHER_EVENT_TYPE,
    ]
    assert (queued.target_event_type, apex.target_event_type) == (
        "QueuedExecution",
        "ApexExecution",
    )


def test_nothing_is_compared_across_fields() -> None:
    log = _interpret(
        COLUMNS,
        _row(
            TIMESTAMP="19990101000000.000",
            TIMESTAMP_DERIVED="2030-12-31T23:59:59.999Z",
            USER_ID="005TESTUSER0001",
            USER_ID_DERIVED="005OTHERUSER002AAA",
        ),
    )

    assert log.records[0].event.timestamp == "19990101000000.000"
    assert log.issues == ()


def test_evidence_and_raw_values_resolve_to_the_source() -> None:
    entry_point = 'line one\nline "two", three'
    parsed = _parse(_csv(COLUMNS, _row(ENTRY_POINT=entry_point), _row()))
    log = interpret_queued_execution_log(parsed)
    first, second = log.records

    assert (first.evidence.source_line_start, first.evidence.source_line_end) == (2, 3)
    assert (second.evidence.source_line_start, second.evidence.source_line_end) == (4, 4)
    assert record_text(parsed, first.evidence) == (
        ",".join(map(_quote, _row(ENTRY_POINT=entry_point))) + "\n"
    )
    assert log.raw_value(first, "ENTRY_POINT") == entry_point
    assert log.header == tuple(COLUMNS)
    assert log.filename == "queued.csv"


def test_records_of_another_log_are_rejected() -> None:
    log = _interpret(COLUMNS, _row())
    other = _interpret(COLUMNS, _row())
    apex = interpret_event_log(_parse(_csv(COLUMNS, _row(EVENT_TYPE="ApexExecution"))))

    for record in (other.records[0], apex.records[0], replace(log.records[0])):
        with pytest.raises(ValueError, match="does not belong to this log"):
            log.raw_value(record, "JOB_ID")
        with pytest.raises(ValueError, match="does not belong to this log"):
            log.field_state(record, "JOB_ID")


def test_own_records_work_when_filtered_or_copied_with_the_log() -> None:
    log = _interpret(COLUMNS, _row(JOB_ID="first"), _row(JOB_ID="second"))
    filtered = replace(log, records=log.records[1:])

    assert filtered.raw_value(filtered.records[0], "JOB_ID") == "second"
    for duplicate in (copy.deepcopy(log), pickle.loads(pickle.dumps(log))):
        assert duplicate == log
        assert duplicate.raw_value(duplicate.records[1], "JOB_ID") == "second"


# Marker values that satisfy each type, so they reach the converted attributes.
SECRETS = {
    **{name: f"Zq7-{position}-text" for position, name in enumerate(STRING_COLUMNS)},
    "EVENT_TYPE": "QueuedExecution",
    **{name: f"Zq7{position:012d}" for position, name in enumerate(ID_COLUMNS)},
    "RUN_TIME": "918273.1",
    "CPU_TIME": "918273.2",
    "DB_TOTAL_TIME": "918273.3",
    "TIMESTAMP_DERIVED": "2077-07-07T07:07:07.777Z",
}


def test_no_source_value_appears_in_any_repr() -> None:
    log = _interpret([*COLUMNS, "EXTRA"], [*[SECRETS[n] for n in COLUMNS], "Zq7-extra"])
    record = log.records[0]

    assert record.disposition is EventRecordDisposition.QUEUED_EXECUTION
    assert record.invalid_columns == ()
    assert all(getattr(record.event, name) is not None for name in EXPECTED)
    assert [item.name for item in fields(record.event) if item.repr] == [
        "evidence",
        "status",
    ]
    for shown in (log, record, record.event, *log.issues):
        for text in (repr(shown), str(shown)):
            for marker in ("Zq7", "918273", "2077"):
                assert marker not in text


def test_no_source_value_appears_in_any_message() -> None:
    log = _interpret(
        COLUMNS,
        _row(
            ORGANIZATION_ID="Zq7-bad-id",
            RUN_TIME="Zq7-bad-number",
            TIMESTAMP_DERIVED="Zq7-bad-date",
        ),
        _row(EVENT_TYPE="Zq7-other-type"),
    )

    assert len(log.issues) == 4
    for issue in log.issues:
        assert "Zq7" not in issue.message
        assert "Zq7" not in repr(issue)
    with pytest.raises(ValueError) as raised:
        log.raw_value(replace(log.records[0]), "RUN_TIME")
    assert "Zq7" not in str(raised.value)


@pytest.mark.parametrize(
    ("text", "dispositions"),
    [
        (_csv(COLUMNS), []),
        (
            _csv(COLUMNS, _row(EVENT_TYPE="ApexExecution")),
            [EventRecordDisposition.OTHER_EVENT_TYPE],
        ),
    ],
    ids=["header-only", "no-matching-record"],
)
def test_log_without_queued_events_keeps_its_target_type(
    text: str, dispositions: list[EventRecordDisposition]
) -> None:
    log = interpret_queued_execution_log(_parse(text))

    assert log.target_event_type == "QueuedExecution"
    assert [record.disposition for record in log.records] == dispositions


def test_observed_shape_fixture() -> None:
    source = ingest_csv(FIXTURES / "observed_shape.csv")
    parsed = parse_csv(source, source_id="observed", manifest=QUEUED_EXECUTION_MANIFEST)
    log = interpret_queued_execution_log(parsed)

    assert log.header == tuple(COLUMNS)
    assert log.issues == ()
    assert log.parser_diagnostics == ()
    assert [record.disposition for record in log.records] == [
        EventRecordDisposition.QUEUED_EXECUTION
    ] * 3
    for record in log.records:
        assert [
            name
            for name in COLUMNS
            if log.field_state(record, name) is FieldState.BLANK
        ] == [
            "SESSION_KEY",
            "LOGIN_KEY",
            "REQUEST_STATUS",
            "CLIENT_IP",
            "URI_ID_DERIVED",
        ]
        assert len(record.event.request_id) == 22
        assert record.event.request_status is None


def test_mixed_rows_fixture() -> None:
    parsed = parse_csv(
        ingest_csv(FIXTURES / "mixed_rows.csv"),
        source_id="mixed",
        manifest=QUEUED_EXECUTION_MANIFEST,
    )
    log = interpret_queued_execution_log(parsed)

    assert [record.disposition for record in log.records] == [
        EventRecordDisposition.QUEUED_EXECUTION,
        EventRecordDisposition.OTHER_EVENT_TYPE,
        EventRecordDisposition.MISSING_EVENT_TYPE,
        EventRecordDisposition.WIDTH_MISMATCH,
        EventRecordDisposition.QUEUED_EXECUTION,
    ]
    assert log.records[0].event.entry_point == 'line one\nline "two", three'
    assert log.records[4].invalid_columns == (
        "USER_ID",
        "RUN_TIME",
        "TIMESTAMP_DERIVED",
    )
    assert [issue.code for issue in log.issues] == [
        InterpretationIssueCode.UNRECOGNIZED_EVENT_TYPE,
        InterpretationIssueCode.INVALID_VALUE,
        InterpretationIssueCode.INVALID_VALUE,
        InterpretationIssueCode.INVALID_VALUE,
    ]
    assert len(log.parser_diagnostics) == 1
