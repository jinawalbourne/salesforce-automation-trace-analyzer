"""Interpretation of debug-log governor-limit blocks (ADR 0010).

All log content here is invented.
"""

from __future__ import annotations

import io

import pytest

from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    DomainEvent,
    EventCategory,
    EvidenceRef,
    FindingSeverity,
    InterpretedTrace,
    LimitMeasurement,
    LimitMetric,
    RecordDisposition,
    RecordInterpretation,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import parse_log

START = "10:00:00.0|CUMULATIVE_LIMIT_USAGE"
HEADER = "10:00:00.1|LIMIT_USAGE_FOR_NS|(default)|"
END = "10:00:00.2|CUMULATIVE_LIMIT_USAGE_END"
LINE = "  Queries: 1 out of 2"


def _interpret_content(content: str) -> InterpretedTrace:
    log = ingest_log(io.BytesIO(content.encode("utf-8")), filename="limits.log")
    return interpret_trace(parse_log(log), source=SourceIdentity("limits"))


def _interpret(*lines: str) -> InterpretedTrace:
    return _interpret_content("".join(f"{line}\n" for line in lines))


def _header(payload: str) -> str:
    return f"10:00:00.1|LIMIT_USAGE_FOR_NS|{payload}"


def _issues(record: RecordInterpretation) -> list[tuple[str, FindingSeverity]]:
    return [(issue.code, issue.severity) for issue in record.issues]


def _measured_lines(trace: InterpretedTrace) -> list[int]:
    return [
        record.evidence.source_line_start
        for record in trace.records
        if record.measurement is not None
    ]


@pytest.mark.parametrize(
    ("line", "name", "used", "limit"),
    [
        ("  Number of SOQL queries: 99 out of 100", "Number of SOQL queries", 99, 100),
        ("\tQueries: 1 out of 2", "Queries", 1, 2),
        (" \t Queries: 1 out of 2", "Queries", 1, 2),
        ("  Queries:1 out of 2", "Queries", 1, 2),
        ("  With: colon: 1 out of 2", "With: colon", 1, 2),
        ("  Queries : 1 out of 2", "Queries ", 1, 2),
        ("  Métrique nouvelle (beta): 1 out of 2", "Métrique nouvelle (beta)", 1, 2),
        ("  Queries: 007 out of 0100", "Queries", 7, 100),
        ("  Queries: 150 out of 100", "Queries", 150, 100),
        ("  Queries: 0 out of 0", "Queries", 0, 0),
        ("  Queries: 1 out of 2 \t ", "Queries", 1, 2),
        (f"  Q: {'9' * 18} out of {'8' * 18}", "Q", int("9" * 18), int("8" * 18)),
    ],
)
def test_valid_measurement_lines(line: str, name: str, used: int, limit: int) -> None:
    header, record = _interpret(HEADER, line).records

    assert record.disposition is RecordDisposition.LIMIT_MEASUREMENT
    assert record.event is None
    assert record.issues == ()
    assert record.measurement == LimitMeasurement(
        EvidenceRef("limits", 2, 2),
        LimitMetric(name, used, limit),
        "(default)",
        header.evidence,
    )


@pytest.mark.parametrize(
    "line",
    [
        "  a: 100,000 out of 5",
        "  a: 1 out of 100,000",
        "  a: 1 out of 100abc",
        "  a: 1 out of 1 000",
        "  a: 1 000 out of 5",
        "  a:  1 out of 2",
        "  a:\t1 out of 2",
        "  : 99 out of 100",
        "  a: 1 out of 2abc: 3 out of 4",
        "  a: -1 out of 2",
        "  a: 1.5 out of 2",
        "  a: 1 out of 2.5",
        "  a: 1 Out Of 2",
        "  a: 1  out of 2",
        "  a: 1 out of  2",
        "  a 1 out of 2",
        "  a: 1 of 2",
        "  a: ５ out of 9",
        "  a: 1 out of 9５",
        "  some other text",
        f"  a: {'9' * 19} out of 5: 1 out of 2",
    ],
)
def test_nonmatching_indented_line_closes_the_block_with_a_warning(line: str) -> None:
    _, record, following = _interpret(HEADER, line, LINE).records

    assert record.disposition is RecordDisposition.UNSTRUCTURED
    assert record.measurement is None
    assert _issues(record) == [("UNRECOGNIZED_LIMIT_LINE", FindingSeverity.WARNING)]
    assert following == RecordInterpretation(
        EvidenceRef("limits", 3, 3), RecordDisposition.UNSTRUCTURED
    )


@pytest.mark.parametrize(
    ("used_digits", "limit_digits", "accepted"),
    [(18, 18, True), (19, 1, False), (1, 19, False), (5000, 1, False), (1, 5000, False)],
)
def test_numbers_are_bounded_to_18_digits(
    used_digits: int, limit_digits: int, accepted: bool
) -> None:
    line = f"  Queries: {'1' * used_digits} out of {'1' * limit_digits}"

    inside = _interpret(HEADER, line).records[1]
    outside = _interpret(line).records[0]

    assert (inside.measurement is not None) is accepted
    assert [code for code, _ in _issues(inside)] == (
        [] if accepted else ["UNRECOGNIZED_LIMIT_LINE"]
    )
    assert outside == RecordInterpretation(
        EvidenceRef("limits", 1, 1), RecordDisposition.UNSTRUCTURED
    )


@pytest.mark.parametrize(
    "suffix",
    [
        " ******* CLOSE TO LIMIT",
        "    ******* CLOSE TO LIMIT  ",
        "\t******* CLOSE TO LIMIT\t",
    ],
)
def test_recognized_annotation_raises_no_issue(suffix: str) -> None:
    record = _interpret(HEADER, LINE + suffix).records[1]

    assert record.measurement is not None
    assert record.measurement.metric == LimitMetric("Queries", 1, 2)
    assert record.issues == ()


@pytest.mark.parametrize(
    "suffix",
    [
        " ****** CLOSE TO LIMIT",
        " ******** CLOSE TO LIMIT",
        " ******* close to limit",
        " ******* CLOSE TO LIMIT!",
        " ******* CLOSE  TO LIMIT",
        " (estimated)",
        " x5",
    ],
)
def test_unfamiliar_suffix_is_informational_and_keeps_the_block_open(
    suffix: str,
) -> None:
    _, record, following = _interpret(HEADER, LINE + suffix, LINE).records

    assert record.disposition is RecordDisposition.LIMIT_MEASUREMENT
    assert record.measurement is not None
    assert record.measurement.metric == LimitMetric("Queries", 1, 2)
    assert _issues(record) == [("UNRECOGNIZED_LIMIT_SUFFIX", FindingSeverity.INFO)]
    assert following.measurement is not None


@pytest.mark.parametrize(
    "suffix",
    ["******* CLOSE TO LIMIT", ",000", "abc", "%", " 5", " 5 more", "\xa0"],
)
def test_suffix_needs_whitespace_and_must_not_start_with_a_digit(suffix: str) -> None:
    record = _interpret(HEADER, LINE + suffix).records[1]

    assert record.measurement is None
    assert [code for code, _ in _issues(record)] == ["UNRECOGNIZED_LIMIT_LINE"]


@pytest.mark.parametrize(
    "line",
    [
        LINE,
        LINE + " ******* CLOSE TO LIMIT",
        "  a: 100,000 out of 5",
        "  some other text",
    ],
)
def test_lines_outside_a_block_are_left_alone(line: str) -> None:
    record = _interpret(line).records[0]

    assert record == RecordInterpretation(
        EvidenceRef("limits", 1, 1), RecordDisposition.UNSTRUCTURED
    )


_CLOSERS = {
    "blank": "",
    "spaces": "   ",
    "tab": "\t",
    "unindented measurement": "Queries: 1 out of 2",
    "unindented text": "some other text",
    "indented text": "  some other text",
    "start marker": START,
    "end marker": END,
    "other event": "10:00:00.3|EXECUTION_FINISHED",
    "inline limit event": "10:00:00.3|TESTING_LIMITS|Queries:1",
    "unknown event": "10:00:00.3|SOMETHING_NEW|x",
    "malformed event": "10:00:00.3|",
    "indented malformed event": "  bad|EVENT_NAME|x",
}


@pytest.mark.parametrize("closer", _CLOSERS.values(), ids=_CLOSERS.keys())
def test_any_other_record_closes_the_block(closer: str) -> None:
    trace = _interpret(HEADER, LINE, closer, LINE)

    assert _measured_lines(trace) == [2]
    assert trace.records[3] == RecordInterpretation(
        EvidenceRef("limits", 4, 4), RecordDisposition.UNSTRUCTURED
    )
    # Only a non-blank indented line is reported for ending the block.
    codes = [code for code, _ in _issues(trace.records[2])]
    assert ("UNRECOGNIZED_LIMIT_LINE" in codes) is (closer == "  some other text")


def test_only_unstructured_indented_lines_are_reported_as_unrecognized() -> None:
    trace = _interpret(HEADER, "  bad|EVENT_NAME|x")

    assert [code for code, _ in _issues(trace.records[1])] == ["MALFORMED_PARSER_RECORD"]


def test_end_of_file_keeps_the_measurements_already_seen() -> None:
    trace = _interpret_content(f"{HEADER}\n{LINE}\n{LINE}")

    assert _measured_lines(trace) == [2, 3]


def test_each_new_header_opens_its_own_block() -> None:
    trace = _interpret(
        HEADER, LINE, HEADER, LINE, _header("invented_ns|"), LINE
    )

    assert [
        (
            record.evidence.source_line_start,
            record.measurement.namespace,
            record.measurement.header_evidence.source_line_start,
        )
        for record in trace.records
        if record.measurement is not None
    ] == [(2, "(default)", 1), (4, "(default)", 3), (6, "invented_ns", 5)]


@pytest.mark.parametrize("namespace", ["invented_ns", "Name With Spaces", " padded "])
def test_custom_namespace_is_kept_verbatim(namespace: str) -> None:
    header, record = _interpret(_header(f"{namespace}|"), LINE).records

    assert header.disposition is RecordDisposition.INTERPRETED_EVENT
    assert header.event.details.namespace == namespace
    assert record.measurement.namespace == namespace


@pytest.mark.parametrize(
    "payload", ["", "|", "   |", "Queries: 80 out of 100", "a:b|"]
)
def test_invalid_namespace_is_diagnosed_and_opens_no_block(payload: str) -> None:
    header, record = _interpret(_header(payload), LINE).records

    assert header.disposition is RecordDisposition.INCOMPLETE_EVENT
    assert _issues(header) == [("INVALID_LIMIT_NAMESPACE", FindingSeverity.WARNING)]
    assert header.event.details.namespace is None
    assert record == RecordInterpretation(
        EvidenceRef("limits", 2, 2), RecordDisposition.UNSTRUCTURED
    )


def test_header_without_a_namespace_keeps_its_inline_metric() -> None:
    header = _interpret(_header("Queries: 80 out of 100")).records[0]

    assert header.event.details.metrics == (LimitMetric("Queries", 80, 100),)
    assert header.event.details.namespace is None


def test_missing_payload_uses_the_existing_diagnostic_and_opens_no_block() -> None:
    header, record = _interpret("10:00:00.1|LIMIT_USAGE_FOR_NS", LINE).records

    assert [code for code, _ in _issues(header)] == ["MISSING_PAYLOAD"]
    assert record.measurement is None


def test_invalid_header_closes_the_previous_block() -> None:
    trace = _interpret(HEADER, LINE, _header("|"), LINE)

    assert _measured_lines(trace) == [2]


def test_inline_metrics_and_measurements_coexist() -> None:
    header, record = _interpret(
        _header("(default)|Queries: 80 out of 100"), "  Rows: 3 out of 4"
    ).records

    assert header.event.details.metrics == (LimitMetric("Queries", 80, 100),)
    assert header.event.details.namespace == "(default)"
    assert record.measurement.metric == LimitMetric("Rows", 3, 4)


@pytest.mark.parametrize(
    "line",
    [
        "10:00:00.1|FLOW_ELEMENT_LIMIT_USAGE|301|SOQL queries: 1",
        "10:00:00.1|TESTING_LIMITS|(default)|",
    ],
)
def test_only_limit_usage_for_ns_opens_a_block(line: str) -> None:
    trace = _interpret(line, LINE)

    assert trace.records[0].event.details.namespace is None
    assert _measured_lines(trace) == []


@pytest.mark.parametrize("line", [START, END, f"{START}|ignored"])
def test_cumulative_markers_are_recognized_without_details(line: str) -> None:
    trace = _interpret(line)
    record = trace.records[0]

    assert record.disposition is RecordDisposition.INTERPRETED_EVENT
    assert record.event.category is EventCategory.GOVERNOR_LIMIT
    assert record.event.details is None
    assert record.issues == ()
    assert trace.diagnostics == ()


def test_header_needs_no_start_marker() -> None:
    assert _measured_lines(_interpret(HEADER, LINE)) == [2]


@pytest.mark.parametrize("marker", [START, END])
def test_a_marker_during_a_block_closes_it_without_pairing_issues(marker: str) -> None:
    trace = _interpret(START, HEADER, LINE, marker, LINE, HEADER, LINE)

    assert _measured_lines(trace) == [3, 7]
    assert trace.issues == ()
    assert trace.diagnostics == ()


def test_end_marker_without_a_start_marker_is_ordinary() -> None:
    trace = _interpret(END, HEADER, LINE)

    assert _measured_lines(trace) == [3]
    assert trace.issues == ()


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_every_physical_line_keeps_one_entry_and_its_evidence(ending: str) -> None:
    lines = [
        "66.0 APEX_CODE,DEBUG",
        START,
        HEADER,
        LINE + " ******* CLOSE TO LIMIT",
        "  some other text",
        "",
        "99:99:99.0|USER_DEBUG|bad clock",
        "10:00:00.1|SOMETHING_NEW|x",
        END,
    ]
    content = "".join(f"{line}{ending}" for line in lines)
    log = ingest_log(io.BytesIO(content.encode("utf-8")), filename="limits.log")
    parsed = parse_log(log)
    trace = interpret_trace(parsed, source=SourceIdentity("limits"))

    assert "".join(record.raw_text for record in parsed.records) == content
    assert [record.evidence for record in trace.records] == [
        EvidenceRef("limits", number, number) for number in range(1, len(lines) + 1)
    ]
    assert [record.disposition.value for record in trace.records] == [
        "UNSTRUCTURED",
        "INTERPRETED_EVENT",
        "INTERPRETED_EVENT",
        "LIMIT_MEASUREMENT",
        "UNSTRUCTURED",
        "UNSTRUCTURED",
        "MALFORMED",
        "UNKNOWN_EVENT",
        "INTERPRETED_EVENT",
    ]
    assert trace.records[3].issues == ()
    assert EvidenceRef("limits", 4, 4) not in trace.uninterpreted_records


def test_issue_messages_do_not_quote_source_lines() -> None:
    trace = _interpret(
        HEADER,
        "  Queries: 1 out of 2 SENTINEL_SUFFIX",
        "  SENTINEL_LINE",
        _header("SENTINEL_NAMESPACE: 1|"),
    )

    assert len(trace.issues) == 3
    assert all("SENTINEL" not in issue.message for issue in trace.issues)


def test_measurement_and_disposition_require_each_other() -> None:
    evidence = EvidenceRef("limits", 2, 2)
    measurement = LimitMeasurement(
        evidence, LimitMetric("Queries", 1, 2), "(default)", EvidenceRef("limits", 1, 1)
    )
    event = DomainEvent(evidence, "USER_DEBUG", EventCategory.CONTEXT, None)

    with pytest.raises(ValueError, match="require each other"):
        RecordInterpretation(evidence, RecordDisposition.LIMIT_MEASUREMENT)
    with pytest.raises(ValueError, match="require each other"):
        RecordInterpretation(
            evidence, RecordDisposition.UNSTRUCTURED, measurement=measurement
        )
    with pytest.raises(ValueError, match="cannot hold an event"):
        RecordInterpretation(
            evidence,
            RecordDisposition.LIMIT_MEASUREMENT,
            event,
            measurement=measurement,
        )
