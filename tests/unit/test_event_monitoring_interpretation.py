from __future__ import annotations

import copy
import csv
import io
import pickle
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.event_monitoring_csv_ingestion import (
    ingest_csv,
)
from salesforce_automation_trace_analyzer.event_monitoring_csv_parsing import (
    CsvSchemaError,
    MalformedCsvError,
    parse_csv,
    record_text,
)
from salesforce_automation_trace_analyzer.event_monitoring_interpretation import (
    interpret_event_log,
)
from salesforce_automation_trace_analyzer.event_monitoring_schemas import (
    APEX_EXECUTION_MANIFEST,
    APEX_EXECUTION_QUIDDITY_MEANINGS,
)
from salesforce_automation_trace_analyzer.models.event_monitoring import (
    EventRecordDisposition,
    FieldState,
    InterpretationIssueCode,
    InterpretedEventLog,
    Quiddity,
)
from salesforce_automation_trace_analyzer.models.event_monitoring_csv import (
    CsvDiagnosticCode,
    CsvEvidence,
    ParsedCsv,
)
from salesforce_automation_trace_analyzer.models.evidence import EvidenceStatus
from salesforce_automation_trace_analyzer.models.results import FindingSeverity


FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "csv" / "apex_execution"

# Every value is invented.
VALID = {
    "EVENT_TYPE": "ApexExecution",
    "TIMESTAMP": "20000101000000.000",
    "REQUEST_ID": "SYNTHETIC-REQUEST",
    "ORGANIZATION_ID": "00Dxx0000000001",
    "USER_ID": "005xx0000000001",
    "RUN_TIME": "120",
    "CPU_TIME": "45",
    "URI": "/synthetic/uri",
    "SESSION_KEY": "SYNTHSESSION",
    "LOGIN_KEY": "SYNTHLOGIN",
    "EXEC_TIME": "30",
    "DB_TOTAL_TIME": "7",
    "CALLOUT_TIME": "0",
    "NUMBER_SOQL_QUERIES": "2",
    "ENTRY_POINT": "SyntheticClass.run",
    "QUIDDITY": "Q",
    "IS_LONG_RUNNING_REQUEST": "0",
    "BOT_ID": "SYNTHBOT",
    "BOT_SESSION_ID": "SYNTHBOTSESSION",
    "PLANNER_ID": "SYNTHPLANNER",
    "TIMESTAMP_DERIVED": "2000-01-01T00:00:00.123Z",
    "USER_ID_DERIVED": "005xx0000000001AAA",
    "CLIENT_IP": "192.0.2.1",
    "URI_ID_DERIVED": "001xx0000000001AAA",
}
HEADER = tuple(VALID)

STRING_COLUMNS = (
    "TIMESTAMP",
    "REQUEST_ID",
    "URI",
    "SESSION_KEY",
    "LOGIN_KEY",
    "ENTRY_POINT",
    "BOT_ID",
    "BOT_SESSION_ID",
    "PLANNER_ID",
    "CLIENT_IP",
)
ID_COLUMNS = ("ORGANIZATION_ID", "USER_ID", "USER_ID_DERIVED", "URI_ID_DERIVED")
NUMBER_COLUMNS = (
    "RUN_TIME",
    "CPU_TIME",
    "EXEC_TIME",
    "DB_TOTAL_TIME",
    "CALLOUT_TIME",
    "NUMBER_SOQL_QUERIES",
)


def _content(*rows, header=HEADER) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


def _row(header=HEADER, **changes: str) -> list[str]:
    values = {**VALID, **changes}
    return [values.get(name, "") for name in header]


def _parse(content: str, **options) -> ParsedCsv:
    ingested = ingest_csv(io.StringIO(content, newline=""), filename="data.csv")
    return parse_csv(ingested, source_id="apex-1", **options)


def _interpret(*rows, header=HEADER) -> InterpretedEventLog:
    return interpret_event_log(_parse(_content(*rows, header=header)))


def _one(header=HEADER, **changes: str):
    log = _interpret(_row(header, **changes), header=header)
    (record,) = log.records
    return log, record


def _parse_fixture(filename: str) -> ParsedCsv:
    return parse_csv(
        ingest_csv(FIXTURE_DIR / filename),
        source_id="apex-1",
        manifest=APEX_EXECUTION_MANIFEST,
    )


def _assert_invalid(column: str, text: str) -> None:
    log, record = _one(**{column: text})

    assert record.disposition is EventRecordDisposition.APEX_EXECUTION
    assert getattr(record.event, column.lower()) is None
    assert record.invalid_columns == (column,)
    assert log.field_state(record, column) is FieldState.INVALID
    assert log.raw_value(record, column) == text
    (issue,) = log.issues
    assert issue.severity is FindingSeverity.WARNING
    assert issue.code is InterpretationIssueCode.INVALID_VALUE
    assert issue.column_name == column
    assert issue.source_id == "apex-1"
    assert issue.evidence == record.evidence


def _assert_valid(column: str, text: str, expected: object) -> None:
    log, record = _one(**{column: text})
    value = getattr(record.event, column.lower())

    assert value == expected
    assert type(value) is type(expected)
    assert record.invalid_columns == ()
    assert log.issues == ()
    assert log.field_state(record, column) is FieldState.PRESENT


def test_interprets_every_column_of_a_valid_record() -> None:
    log, record = _one()
    event = record.event

    assert record.disposition is EventRecordDisposition.APEX_EXECUTION
    assert record.evidence == CsvEvidence("apex-1", 1, 2, 2)
    assert event.evidence == record.evidence
    assert event.status is EvidenceStatus.OBSERVED
    assert log.issues == ()
    assert log.parser_diagnostics == ()
    assert log.additional_columns == ()
    assert log.source_id == "apex-1"
    assert log.filename == "data.csv"
    assert log.header == HEADER

    assert event.event_type == "ApexExecution"
    for column in STRING_COLUMNS:
        assert getattr(event, column.lower()) == VALID[column]
    for column in ID_COLUMNS:
        assert getattr(event, column.lower()) == VALID[column]
    for column in NUMBER_COLUMNS:
        value = getattr(event, column.lower())
        assert type(value) is Decimal
        assert value == Decimal(VALID[column])
    assert event.quiddity == Quiddity("Q", "Queueable")
    assert event.is_long_running_request is False
    assert event.timestamp_derived == datetime(
        2000, 1, 1, 0, 0, 0, 123000, tzinfo=timezone.utc
    )


def test_raw_values_are_preserved_unchanged() -> None:
    row = _row(RUN_TIME="007.50", USER_ID="not an id", TIMESTAMP="  padded  ")
    log = _interpret(row)
    (record,) = log.records

    assert record.raw_values == tuple(row)
    assert [log.raw_value(record, name) for name in HEADER] == row
    assert log.raw_value(record, "RUN_TIME") == "007.50"


def test_interprets_the_shape_of_the_profiled_export() -> None:
    parsed = _parse_fixture("observed_shape.csv")
    log = interpret_event_log(parsed)

    assert not parsed.source.content.endswith("\n")
    assert "\r" not in parsed.source.content
    assert log.issues == ()
    assert log.parser_diagnostics == ()
    assert [record.disposition for record in log.records] == [
        EventRecordDisposition.APEX_EXECUTION
    ] * 6
    assert [record.evidence.record_number for record in log.records] == list(
        range(1, 7)
    )
    assert [record.event.quiddity.code for record in log.records] == [
        "X", "X", "X", "Q", "X", "X",
    ]
    assert {record.event.quiddity.meaning for record in log.records} == {
        "Queueable",
        "Execute Anonymous",
    }
    for record in log.records:
        assert record.event.is_long_running_request is False
        assert record.event.timestamp == log.raw_value(record, "TIMESTAMP")
        assert record.event.timestamp_derived.tzinfo is timezone.utc
        for column in (
            "URI",
            "CLIENT_IP",
            "BOT_ID",
            "BOT_SESSION_ID",
            "PLANNER_ID",
            "URI_ID_DERIVED",
        ):
            assert getattr(record.event, column.lower()) is None
            assert log.field_state(record, column) is FieldState.BLANK
    assert log.records[1].event.session_key is None
    assert log.records[2].event.login_key is None


@pytest.mark.parametrize("column", [name for name in HEADER if name != "EVENT_TYPE"])
def test_blank_value_is_none_without_an_issue(column: str) -> None:
    log, record = _one(**{column: ""})

    assert getattr(record.event, column.lower()) is None
    assert log.field_state(record, column) is FieldState.BLANK
    assert log.raw_value(record, column) == ""
    assert record.invalid_columns == ()
    assert log.issues == ()


@pytest.mark.parametrize("column", STRING_COLUMNS)
@pytest.mark.parametrize("text", ["  padded  ", " ", "0", "not-a-date", "é,\n\"x\""])
def test_string_values_are_kept_exactly(column: str, text: str) -> None:
    _assert_valid(column, text, text)


@pytest.mark.parametrize("column", ID_COLUMNS)
@pytest.mark.parametrize("text", ["a1B2c3D4e5F6g7H", "a1B2c3D4e5F6g7H8i9"])
def test_accepts_15_and_18_character_ids(column: str, text: str) -> None:
    _assert_valid(column, text, text)


@pytest.mark.parametrize("column", ID_COLUMNS)
@pytest.mark.parametrize(
    "text",
    [
        "a" * 14,
        "a" * 16,
        "a" * 17,
        "a" * 19,
        "a" * 14 + "-",
        "a" * 14 + "_",
        "a" * 14 + "é",
        "a" * 14 + "\uff15",
        " " + "a" * 15,
        "a" * 15 + "\n",
        " ",
    ],
)
def test_rejects_other_id_structures(column: str, text: str) -> None:
    _assert_invalid(column, text)


@pytest.mark.parametrize(
    "text",
    ["0", "12", "-3", "+4", "007", "1.50", "0.000", "1e5", "2.5E-3", "9" * 40],
)
def test_converts_numbers_to_exact_decimals(text: str) -> None:
    _assert_valid("RUN_TIME", text, Decimal(text))


@pytest.mark.parametrize("column", NUMBER_COLUMNS)
def test_every_number_column_is_validated(column: str) -> None:
    _assert_valid(column, "1.5", Decimal("1.5"))
    _assert_invalid(column, "1_000")


@pytest.mark.parametrize(
    "text",
    [
        " 5",
        "5 ",
        "5\n",
        " ",
        "1_000",
        "1,000",
        "\uff15",
        "NaN",
        "nan",
        "Infinity",
        "-inf",
        ".5",
        "5.",
        "1e",
        "0x10",
        "five",
        "--1",
        "1e99999999999999999999",
    ],
)
def test_rejects_other_number_forms(text: str) -> None:
    _assert_invalid("CPU_TIME", text)


def test_unrepresentable_number_is_invalid_when_decimal_does_not_trap() -> None:
    with localcontext() as context:
        context.traps[InvalidOperation] = False

        _assert_invalid("CPU_TIME", "1e99999999999999999999")


def test_boolean_zero_is_false() -> None:
    _assert_valid("IS_LONG_RUNNING_REQUEST", "0", False)


@pytest.mark.parametrize(
    "text", ["1", "true", "false", "TRUE", "False", "00", "0.0", " 0", "0 ", "no"]
)
def test_unverified_boolean_literals_are_invalid(text: str) -> None:
    _assert_invalid("IS_LONG_RUNNING_REQUEST", text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2000-01-01T00:00:00.000Z", datetime(2000, 1, 1, tzinfo=timezone.utc)),
        (
            "2024-02-29T23:59:59.999Z",
            datetime(2024, 2, 29, 23, 59, 59, 999000, tzinfo=timezone.utc),
        ),
    ],
)
def test_converts_the_documented_utc_form(text: str, expected: datetime) -> None:
    _assert_valid("TIMESTAMP_DERIVED", text, expected)


@pytest.mark.parametrize(
    "text",
    [
        "2000-01-01",
        "2000-01-01 00:00:00.000Z",
        "2000-01-01T00:00:00.000",
        "2000-01-01T00:00:00.000z",
        "2000-01-01T00:00:00.000+00:00",
        "2000-01-01T00:00:00Z",
        "2000-01-01T00:00:00.000000Z",
        "20000101T000000.000Z",
        "20000101000000.000",
        "2000-01-01T24:00:00.000Z",
        "2000-01-01T00:60:00.000Z",
        "2000-01-01T00:00:60.000Z",
        "2000-13-01T00:00:00.000Z",
        "2000-01-32T00:00:00.000Z",
        "2023-02-29T00:00:00.000Z",
        "0000-01-01T00:00:00.000Z",
        "2000-01-01T00:00:00.000Z\n",
        " 2000-01-01T00:00:00.000Z",
        "\uff12000-01-01T00:00:00.000Z",
        " ",
    ],
)
def test_rejects_other_date_time_forms(text: str) -> None:
    _assert_invalid("TIMESTAMP_DERIVED", text)


def test_reports_every_invalid_column_of_one_record() -> None:
    log, record = _one(RUN_TIME="x", USER_ID="y", IS_LONG_RUNNING_REQUEST="1")

    assert record.invalid_columns == (
        "USER_ID",
        "RUN_TIME",
        "IS_LONG_RUNNING_REQUEST",
    )
    assert [issue.column_name for issue in log.issues] == list(record.invalid_columns)
    assert record.event.cpu_time == Decimal("45")


@pytest.mark.parametrize(
    ("code", "meaning"), list(APEX_EXECUTION_QUIDDITY_MEANINGS.items())
)
def test_attaches_each_documented_quiddity_meaning(code: str, meaning: str) -> None:
    log, record = _one(QUIDDITY=code)

    assert record.event.quiddity == Quiddity(code, meaning)
    assert log.issues == ()


@pytest.mark.parametrize(
    "code", ["ZZ", "q", "x", " Q", "Q ", " ", "Queueable", "QUEUEABLE"]
)
def test_keeps_unknown_quiddity_codes_without_a_meaning(code: str) -> None:
    log, record = _one(QUIDDITY=code)

    assert record.disposition is EventRecordDisposition.APEX_EXECUTION
    assert record.event.quiddity == Quiddity(code, None)
    assert record.invalid_columns == ()
    assert log.field_state(record, "QUIDDITY") is FieldState.PRESENT
    (issue,) = log.issues
    assert issue.severity is FindingSeverity.INFO
    assert issue.code is InterpretationIssueCode.UNDOCUMENTED_QUIDDITY
    assert issue.column_name == "QUIDDITY"
    assert issue.evidence == record.evidence


@pytest.mark.parametrize(
    "event_type",
    ["QueuedExecution", "apexexecution", "ApexExecution ", "SyntheticOther", " "],
)
def test_other_event_types_are_not_interpreted(event_type: str) -> None:
    log, record = _one(EVENT_TYPE=event_type, RUN_TIME="not-a-number")

    assert record.disposition is EventRecordDisposition.OTHER_EVENT_TYPE
    assert record.event is None
    assert record.invalid_columns == ()
    assert log.raw_value(record, "EVENT_TYPE") == event_type
    assert log.field_state(record, "RUN_TIME") is FieldState.PRESENT
    (issue,) = log.issues
    assert issue.severity is FindingSeverity.INFO
    assert issue.code is InterpretationIssueCode.UNRECOGNIZED_EVENT_TYPE
    assert issue.column_name == "EVENT_TYPE"
    assert issue.evidence == record.evidence


def test_blank_event_type_is_recorded_without_an_issue() -> None:
    log, record = _one(EVENT_TYPE="", RUN_TIME="not-a-number")

    assert record.disposition is EventRecordDisposition.MISSING_EVENT_TYPE
    assert record.event is None
    assert log.field_state(record, "EVENT_TYPE") is FieldState.BLANK
    assert log.raw_value(record, "EVENT_TYPE") == ""
    assert log.issues == ()


def test_missing_event_type_column_is_distinct_from_a_blank_value() -> None:
    header = tuple(name for name in HEADER if name != "EVENT_TYPE")
    log, record = _one(header=header)

    assert record.disposition is EventRecordDisposition.MISSING_EVENT_TYPE
    assert record.event is None
    assert log.field_state(record, "EVENT_TYPE") is FieldState.MISSING
    assert log.raw_value(record, "EVENT_TYPE") is None
    (issue,) = log.issues
    assert issue.code is InterpretationIssueCode.MISSING_COLUMN
    assert issue.column_name == "EVENT_TYPE"
    assert issue.evidence == log.header_evidence


@pytest.mark.parametrize("column", [name for name in HEADER if name != "EVENT_TYPE"])
def test_missing_column_is_a_file_level_issue(column: str) -> None:
    header = tuple(name for name in HEADER if name != column)
    log, record = _one(header=header)

    assert record.disposition is EventRecordDisposition.APEX_EXECUTION
    assert getattr(record.event, column.lower()) is None
    assert log.field_state(record, column) is FieldState.MISSING
    assert log.raw_value(record, column) is None
    (issue,) = log.issues
    assert issue.severity is FindingSeverity.WARNING
    assert issue.code is InterpretationIssueCode.MISSING_COLUMN
    assert issue.column_name == column
    assert column in issue.message
    assert issue.evidence == CsvEvidence("apex-1", None, 1, 1)


def test_keeps_additional_columns_uninterpreted() -> None:
    header = (*HEADER, "NEW_COLUMN", "OTHER_COLUMN")
    row = [*_row(), "kept value", ""]
    log = _interpret(row, row, header=header)
    record = log.records[0]

    assert log.additional_columns == ("NEW_COLUMN", "OTHER_COLUMN")
    assert log.raw_value(record, "NEW_COLUMN") == "kept value"
    assert log.field_state(record, "NEW_COLUMN") is FieldState.PRESENT
    assert log.field_state(record, "OTHER_COLUMN") is FieldState.BLANK
    assert log.field_state(record, "NEVER_DECLARED") is FieldState.MISSING
    assert record.event.run_time == Decimal("120")
    # One file-level issue per column, not one per record.
    assert [issue.code for issue in log.issues] == [
        InterpretationIssueCode.ADDITIONAL_COLUMN
    ] * 2
    assert [issue.column_name for issue in log.issues] == [
        "NEW_COLUMN",
        "OTHER_COLUMN",
    ]
    assert {issue.severity for issue in log.issues} == {FindingSeverity.INFO}


def test_maps_values_by_header_name_not_position() -> None:
    header = tuple(reversed(HEADER))
    log, record = _one(header=header)
    _, ordered = _one()

    assert log.issues == ()
    assert record.raw_values == tuple(reversed(ordered.raw_values))
    for name in HEADER:
        assert getattr(record.event, name.lower()) == getattr(
            ordered.event, name.lower()
        )


def test_header_names_are_matched_exactly() -> None:
    header = tuple("run_time" if name == "RUN_TIME" else name for name in HEADER)
    log, record = _one(header=header)

    assert record.event.run_time is None
    assert [(issue.code, issue.column_name) for issue in log.issues] == [
        (InterpretationIssueCode.MISSING_COLUMN, "RUN_TIME"),
        (InterpretationIssueCode.ADDITIONAL_COLUMN, "run_time"),
    ]


def test_header_only_source_has_no_records_or_issues() -> None:
    log = _interpret()

    assert log.records == ()
    assert log.issues == ()


def test_every_record_has_one_entry_in_source_order() -> None:
    parsed = _parse_fixture("mixed_rows.csv")
    log = interpret_event_log(parsed)

    assert [record.disposition for record in log.records] == [
        EventRecordDisposition.APEX_EXECUTION,
        EventRecordDisposition.OTHER_EVENT_TYPE,
        EventRecordDisposition.MISSING_EVENT_TYPE,
        EventRecordDisposition.WIDTH_MISMATCH,
        EventRecordDisposition.WIDTH_MISMATCH,
        EventRecordDisposition.WIDTH_MISMATCH,
        EventRecordDisposition.APEX_EXECUTION,
    ]
    assert [record.evidence for record in log.records] == [
        record.evidence for record in parsed.records
    ]
    assert [record.raw_values for record in log.records] == [
        record.fields for record in parsed.records
    ]
    assert [(issue.code, issue.evidence.record_number) for issue in log.issues] == [
        (InterpretationIssueCode.UNRECOGNIZED_EVENT_TYPE, 2),
        (InterpretationIssueCode.INVALID_VALUE, 7),
    ]


def test_wrong_width_records_are_not_mapped_by_position() -> None:
    parsed = _parse_fixture("mixed_rows.csv")
    log = interpret_event_log(parsed)
    short, long, blank = log.records[3:6]

    assert [len(record.raw_values) for record in (short, long, blank)] == [23, 25, 0]
    for record in (short, long, blank):
        assert record.event is None
        assert record.invalid_columns == ()
        assert log.raw_value(record, "EVENT_TYPE") is None
        assert log.field_state(record, "EVENT_TYPE") is FieldState.UNMAPPED
        assert log.field_state(record, "NOT_A_COLUMN") is FieldState.MISSING
    # The parser's diagnostics are carried over unchanged, not turned into issues.
    assert log.parser_diagnostics == parsed.diagnostics
    assert [diagnostic.code for diagnostic in log.parser_diagnostics] == [
        CsvDiagnosticCode.ROW_WIDTH_MISMATCH
    ] * 3


def test_evidence_resolves_to_the_original_multiline_record() -> None:
    parsed = _parse_fixture("mixed_rows.csv")
    log = interpret_event_log(parsed)
    record = log.records[-1]

    evidence = record.event.evidence
    assert evidence.source_line_end == evidence.source_line_start + 1
    text = record_text(parsed, evidence)
    assert "SYNTHETIC-REQUEST-0006" in text
    assert 'second, ""quoted"" line' in text
    assert record.event.entry_point == 'SyntheticClass.run\nsecond, "quoted" line'


def test_interpretation_is_deterministic_and_leaves_the_parse_unchanged() -> None:
    parsed = _parse_fixture("mixed_rows.csv")
    before = _parse_fixture("mixed_rows.csv")

    assert interpret_event_log(parsed) == interpret_event_log(parsed)
    assert parsed == before


def test_a_record_of_another_source_is_rejected() -> None:
    log, record = _one()
    other = interpret_event_log(
        parse_csv(
            ingest_csv(io.StringIO(_content(_row())), filename="other.csv"),
            source_id="apex-2",
        )
    )

    with pytest.raises(ValueError, match="does not belong"):
        other.raw_value(record, "URI")
    with pytest.raises(ValueError, match="does not belong"):
        other.field_state(record, "NOT_A_COLUMN")


def _assert_foreign(log: InterpretedEventLog, record, column: str) -> None:
    for accessor in (log.raw_value, log.field_state):
        with pytest.raises(ValueError, match="does not belong"):
            accessor(record, column)


# Both logs below use the source ID "apex-1".
@pytest.mark.parametrize("column", ["URI", "CLIENT_IP", "NOT_A_COLUMN"])
def test_rejects_a_record_from_a_log_that_reuses_the_source_id(column: str) -> None:
    log, record = _one()
    other, other_record = _one(header=tuple(reversed(HEADER)), URI="/other")

    _assert_foreign(log, other_record, column)
    _assert_foreign(other, record, column)


def test_rejects_an_equal_record_that_has_a_different_header() -> None:
    log = _interpret(["x", "y"], header=("URI", "CLIENT_IP"))
    other = _interpret(["x", "y"], header=("CLIENT_IP", "URI"))

    assert log.records == other.records
    _assert_foreign(log, other.records[0], "URI")


def test_rejects_a_narrower_foreign_record_without_an_index_error() -> None:
    log, _ = _one()
    other = _interpret(["/narrow"], header=("URI",))

    _assert_foreign(log, other.records[0], "URI_ID_DERIVED")


def test_rejects_a_record_numbered_beyond_the_log() -> None:
    log, _ = _one()
    longer = _interpret(_row(), _row())

    _assert_foreign(log, longer.records[1], "URI")


def test_rejects_a_record_from_a_second_interpretation_and_a_copy() -> None:
    parsed = _parse(_content(_row()))
    log = interpret_event_log(parsed)

    _assert_foreign(log, interpret_event_log(parsed).records[0], "URI")
    _assert_foreign(log, replace(log.records[0]), "URI")


@pytest.mark.parametrize(
    "duplicate",
    [copy.deepcopy, lambda log: pickle.loads(pickle.dumps(log))],
    ids=["deepcopy", "pickle"],
)
def test_a_copied_log_accepts_its_own_records(duplicate) -> None:
    log = duplicate(_one()[0])

    assert log.raw_value(log.records[0], "URI") == VALID["URI"]
    assert log.field_state(log.records[0], "URI") is FieldState.PRESENT


def _three_records() -> InterpretedEventLog:
    return _interpret(*(_row(URI=f"/{number}") for number in (1, 2, 3)))


@pytest.mark.parametrize(
    "order", [(1,), (1, 2), (2, 0, 1)], ids=["one", "tail", "reordered"]
)
def test_accepts_its_records_after_filtering_or_reordering(
    order: tuple[int, ...],
) -> None:
    log = _three_records()
    changed = replace(log, records=tuple(log.records[index] for index in order))

    assert [changed.raw_value(record, "URI") for record in changed.records] == [
        f"/{index + 1}" for index in order
    ]
    for record in changed.records:
        assert changed.field_state(record, "URI") is FieldState.PRESENT


def test_accepts_records_interpreted_from_a_subset_of_parsed_records() -> None:
    parsed = _parse(_content(*(_row(URI=f"/{number}") for number in (1, 2, 3))))
    log = interpret_event_log(replace(parsed, records=parsed.records[1:]))

    assert [log.raw_value(record, "URI") for record in log.records] == ["/2", "/3"]
    assert log.field_state(log.records[0], "URI") is FieldState.PRESENT


def test_a_filtered_log_still_rejects_records_it_does_not_hold() -> None:
    log = _three_records()
    filtered = replace(log, records=log.records[1:])

    _assert_foreign(filtered, log.records[0], "URI")
    _assert_foreign(filtered, replace(filtered.records[0]), "URI")
    _assert_foreign(filtered, _three_records().records[1], "URI")


@pytest.mark.parametrize("column", NUMBER_COLUMNS)
@pytest.mark.parametrize("text", [".5", "\uff15"], ids=["form", "full-width"])
def test_invalid_number_message(column: str, text: str) -> None:
    log, _ = _one(**{column: text})

    assert [(issue.column_name, issue.message) for issue in log.issues] == [
        (
            column,
            f"Value of {column} is not a representable number of the form "
            "[+|-]digits[.digits][(e|E)[+|-]digits] using ASCII digits.",
        )
    ]


@pytest.mark.parametrize("column", ID_COLUMNS)
def test_invalid_id_message(column: str) -> None:
    log, _ = _one(**{column: "bad"})

    assert [(issue.column_name, issue.message) for issue in log.issues] == [
        (column, f"Value of {column} is not 15 or 18 ASCII letters or digits.")
    ]


@pytest.mark.parametrize(
    ("column", "message"),
    [
        (
            "IS_LONG_RUNNING_REQUEST",
            "Value of IS_LONG_RUNNING_REQUEST is not the verified Boolean "
            'literal "0".',
        ),
        (
            "TIMESTAMP_DERIVED",
            "Value of TIMESTAMP_DERIVED is not a UTC date-time of the form "
            "YYYY-MM-DDTHH:MM:SS.sssZ.",
        ),
    ],
)
def test_invalid_boolean_and_date_time_messages(column: str, message: str) -> None:
    log, _ = _one(**{column: "bad"})

    assert [(issue.column_name, issue.message) for issue in log.issues] == [
        (column, message)
    ]


@pytest.mark.parametrize("position", [1, 3, 25])
def test_additional_column_message_gives_its_header_position(position: int) -> None:
    header = list(HEADER)
    header.insert(position - 1, "NEW_COLUMN")
    log, _ = _one(header=tuple(header))

    assert [(issue.column_name, issue.message) for issue in log.issues] == [
        (
            "NEW_COLUMN",
            f"Header column {position} is not a known ApexExecution column; "
            "its values are kept uninterpreted.",
        )
    ]


def test_interpreted_models_are_immutable() -> None:
    log, record = _one()

    for target, attribute in (
        (log, "records"),
        (record, "disposition"),
        (record.event, "run_time"),
        (record.event.quiddity, "meaning"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(target, attribute, None)


def _rendered(log: InterpretedEventLog) -> str:
    parts = [repr(log), str(log)]
    for record in log.records:
        parts.append(repr(record))
        if record.event is not None:
            parts.extend([repr(record.event), repr(record.event.quiddity)])
    for issue in log.issues:
        parts.extend([repr(issue), issue.message])
    return "\n".join(parts)


def test_repr_and_messages_exclude_invalid_and_uninterpreted_values() -> None:
    header = (*HEADER, "MARKERHEADER")
    marked = {name: f"MARKER-{name}" for name in HEADER}
    apex = [*_row(**{**marked, "EVENT_TYPE": "ApexExecution"}), "MARKER-EXTRA"]
    other = [*_row(**marked), "MARKER-EXTRA"]
    short = ["MARKER-SHORT"]

    log = _interpret(apex, other, short, header=header)
    rendered = _rendered(log)

    assert log.records[0].invalid_columns
    assert "MARKER" not in rendered


def test_repr_and_messages_exclude_valid_values() -> None:
    markers = {
        "TIMESTAMP": "88887777666655.444",
        "ORGANIZATION_ID": "MarkerOrgId0001",
        "USER_ID": "MarkerUsrId0001",
        "USER_ID_DERIVED": "MarkerUsrDerived01",
        "URI_ID_DERIVED": "MarkerUriDerived01",
        "RUN_TIME": "987654321",
        "TIMESTAMP_DERIVED": "1999-09-09T09:09:09.999Z",
        **{name: f"MARKER-{name}" for name in STRING_COLUMNS if name != "TIMESTAMP"},
        "QUIDDITY": "MARKERCODE",
    }

    log, record = _one(**markers)
    rendered = _rendered(log)

    assert record.invalid_columns == ()
    for text in (*markers.values(), "marker", "987654321", "1999"):
        assert text.lower() not in rendered.lower(), text


class _Marker:
    def __repr__(self) -> str:
        return "EXPOSED-MARKER"


# Putting a marker in the attribute catches exposure whatever the field's type.
@pytest.mark.parametrize("column", HEADER)
def test_no_source_derived_attribute_appears_in_repr(column: str) -> None:
    log, record = _one()
    event = replace(record.event, **{column.lower(): _Marker()})
    marked = replace(record, event=event)

    assert len(HEADER) == 24
    for shown in (event, marked, replace(log, records=(marked,))):
        assert "EXPOSED-MARKER" not in repr(shown)


def test_quiddity_code_does_not_appear_in_repr() -> None:
    assert "EXPOSED-MARKER" not in repr(Quiddity(_Marker(), None))


def test_manifest_is_not_needed_and_changes_nothing() -> None:
    content = _content(_row())

    assert interpret_event_log(_parse(content)) == interpret_event_log(
        _parse(content, manifest=APEX_EXECUTION_MANIFEST)
    )


def test_csv_layer_still_accepts_a_source_without_every_column() -> None:
    parsed = _parse("EVENT_TYPE\nApexExecution\n", manifest=APEX_EXECUTION_MANIFEST)

    assert parsed.header == ("EVENT_TYPE",)
    assert parsed.diagnostics == ()


@pytest.mark.parametrize(
    ("content", "error"),
    [
        ("EVENT_TYPE,EVENT_TYPE\nApexExecution,ApexExecution\n", CsvSchemaError),
        ('EVENT_TYPE\n"ApexExecution\n', MalformedCsvError),
    ],
)
def test_csv_layer_still_rejects_the_whole_source(
    content: str, error: type[Exception]
) -> None:
    with pytest.raises(error):
        _parse(content, manifest=APEX_EXECUTION_MANIFEST)


def test_interpretation_does_not_change_the_field_size_limit() -> None:
    limit = csv.field_size_limit()

    _one()

    assert csv.field_size_limit() == limit
