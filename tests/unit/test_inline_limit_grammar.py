"""Strict grammar for inline limit metrics (ADR 0012).

All log content here is invented.
"""

from __future__ import annotations

import io

import pytest

from salesforce_automation_trace_analyzer.application import analyze_sources
from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    EvidenceRef,
    FindingCode,
    FindingSeverity,
    InterpretedTrace,
    LimitMetric,
    RecordDisposition,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import parse_log

PREFIX = "10:00:00.1 (100)|"
LIMIT_EVENTS = (
    "LIMIT_USAGE_FOR_NS",
    "FLOW_ELEMENT_LIMIT_USAGE",
    "FLOW_START_INTERVIEW_LIMIT_USAGE",
    "FLOW_INTERVIEW_FINISHED_LIMIT_USAGE",
    "TESTING_LIMITS",
)
MALFORMED = "MALFORMED_LIMIT_VALUE"
SUFFIX = "UNRECOGNIZED_LIMIT_SUFFIX"


def _interpret(*lines: str) -> InterpretedTrace:
    content = "".join(f"{line}\n" for line in lines).encode()
    log = ingest_log(io.BytesIO(content), filename="inline.log")
    return interpret_trace(parse_log(log), source=SourceIdentity("inline"))


def _event(payload: str, event_type: str = "TESTING_LIMITS") -> str:
    namespace = "(default)|" if event_type == "LIMIT_USAGE_FOR_NS" else ""
    return f"{PREFIX}{event_type}|{namespace}{payload}"


def _codes(record) -> list[str]:
    return [issue.code for issue in record.issues]


@pytest.mark.parametrize(
    ("payload", "used", "limit"),
    [
        ("Q: 90 out of 100", 90, 100),
        ("Q:90 out of 100", 90, 100),
        ("Q: \t 90 \t out of \t 100 \t ", 90, 100),
        ("Q: 1", 1, None),
        ("Q:1", 1, None),
        ("Q: 007 out of 0100", 7, 100),
        ("Q: 0 out of 0", 0, 0),
        ("Q: 90 out of 100 ******* CLOSE TO LIMIT", 90, 100),
        ("CPU time in ms: 3 out of 15000", 3, 15000),
    ],
)
def test_valid_inline_metrics(payload: str, used: int, limit: int | None) -> None:
    record = _interpret(_event(payload)).records[0]

    (metric,) = record.event.details.metrics
    assert (metric.used, metric.limit) == (used, limit)
    assert record.issues == ()
    assert record.disposition is RecordDisposition.INTERPRETED_EVENT


@pytest.mark.parametrize("event_type", LIMIT_EVENTS)
@pytest.mark.parametrize(
    ("value", "used", "limit"),
    [
        ("95,000 out of 100,000", None, None),
        ("900 out of 1,000", 900, None),
        ("5 out of 100,000", 5, None),
        ("90.000 out of 100", None, 100),
        ("9.5 out of 10", None, 10),
        ("-90 out of 100", None, 100),
        ("+90 out of 100", None, 100),
        ("\u221290 out of 100", None, 100),
        ("90 out of -100", 90, None),
        ("9e2 out of 1000", None, 1000),
        ("0x5A out of 100", None, 100),
        ("90_000 out of 100", None, 100),
        ("90 000 out of 100", None, 100),
        ("90 out of 100 000", 90, None),
        ("9\u00b2 out of 100", None, 100),
        ("\u00b2 out of 100", None, 100),
        ("\u2468 out of 100", None, 100),
        ("out of 100", None, 100),
        ("none out of 100", None, 100),
        ("? out of 100", None, 100),
        ("90 out of", 90, None),
        ("", None, None),
        ("(v2) 90 out of 100", None, 100),
        ("90 of 100", None, None),
        ("90/100", None, None),
        ("90out of100", None, None),
        ("90 out of100", None, None),
        ("90 OUT OF 100", None, None),
        ("90 out  of 100", None, None),
        ("90 out\tof 100", None, None),
        ("90 out\xa0of 100", None, None),
        ("limit 100, used 90", None, None),
        ("1 extra", None, None),
        ("abc90 out of 100", None, 100),
        ("90% out of 100", None, 100),
        ("90 out of 100%", 90, None),
        ("90 out of 100abc", 90, None),
        ("b: 90 out of 100", None, 100),
        ("90\xa0out of 100", None, None),
    ],
)
def test_malformed_values_are_unknown_in_position(
    event_type: str, value: str, used: int | None, limit: int | None
) -> None:
    record = _interpret(_event(f"Q: {value}", event_type)).records[0]

    assert record.event.details.metrics == (LimitMetric("Q", used, limit),)
    assert _codes(record) == [MALFORMED]
    assert record.issues[0].severity is FindingSeverity.WARNING
    assert record.issues[0].evidence == EvidenceRef("inline", 1, 1)
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT


@pytest.mark.parametrize(
    "payload", [": 90 out of 100", "  : 90 out of 100", ":", " : x"]
)
def test_missing_name_gives_no_metric(payload: str) -> None:
    record = _interpret(_event(payload)).records[0]

    assert record.event.details.metrics == ()
    assert _codes(record) == [MALFORMED]
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT


@pytest.mark.parametrize(
    "tail",
    [
        "(5 left)",
        "and 7777",
        "out of 5",
        "******* close to limit",
        "******* CLOSE TO LIMIT now",
        "****** CLOSE TO LIMIT",
    ],
)
def test_unfamiliar_suffix_keeps_values_and_completeness(tail: str) -> None:
    record = _interpret(_event(f"Q: 90 out of 100 {tail}")).records[0]

    assert record.event.details.metrics == (LimitMetric("Q", 90, 100),)
    assert _codes(record) == [SUFFIX]
    assert record.issues[0].severity is FindingSeverity.INFO
    assert record.disposition is RecordDisposition.INTERPRETED_EVENT


@pytest.mark.parametrize("digit", ["5", "\uff15", "\u0663", "\u00b2", "\u2468"])
def test_suffix_must_not_start_with_a_digit(digit: str) -> None:
    record = _interpret(_event(f"Q: 90 out of 100 {digit}")).records[0]

    assert record.event.details.metrics == (LimitMetric("Q", 90, None),)
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT


def test_valid_neighbors_survive_and_each_code_is_reported_once() -> None:
    record = _interpret(
        _event("A: 9,0 out of 10|B: 1 out of 2|: 3|C: x out of y|D: 4 out of 5 z")
    ).records[0]

    assert record.event.details.metrics == (
        LimitMetric("A", None, 10),
        LimitMetric("B", 1, 2),
        LimitMetric("C", None, None),
        LimitMetric("D", 4, 5),
    )
    assert _codes(record) == [MALFORMED, SUFFIX]
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT


def test_issue_messages_quote_nothing() -> None:
    trace = _interpret(
        _event("SENTINEL: SENTINEL out of 5 SENTINEL|SENTINEL 1 out of 2")
    )

    assert len(trace.issues) == 3
    assert all("SENTINEL" not in issue.message for issue in trace.issues)


@pytest.mark.parametrize("event_type", LIMIT_EVENTS)
def test_sentence_style_text_is_noticed_but_not_read(event_type: str) -> None:
    record = _interpret(
        _event("3 ms CPU time, total 24 out of 15000", event_type)
    ).records[0]

    assert record.event.details.metrics == ()
    assert _codes(record) == ["UNREAD_LIMIT_TEXT"]
    assert record.issues[0].severity is FindingSeverity.INFO
    assert record.disposition is RecordDisposition.INTERPRETED_EVENT


@pytest.mark.parametrize(
    "line",
    [
        f"{PREFIX}FLOW_ELEMENT_LIMIT_USAGE|301|nothing readable",
        f"{PREFIX}FLOW_ELEMENT_LIMIT_USAGE|out of memory",
        f"{PREFIX}CUMULATIVE_LIMIT_USAGE|1 out of 2",
        f"{PREFIX}FLOW_BULK_ELEMENT_LIMIT_USAGE|1 SOQL queries, total 2 out of 100",
        f"{PREFIX}USER_DEBUG|[1]|DEBUG|1 out of 2",
    ],
)
def test_unread_text_notice_is_narrow(line: str) -> None:
    trace = _interpret(line)

    assert trace.issues == ()


@pytest.mark.parametrize(
    "event_type",
    ["FLOW_START_INTERVIEW_LIMIT_USAGE", "FLOW_INTERVIEW_FINISHED_LIMIT_USAGE"],
)
@pytest.mark.parametrize(
    ("payload", "name", "used", "limit"),
    [
        ("SOQL queries: 2 out of 100", "SOQL queries", 2, 100),
        ("CPU time in ms: 7 out of 15000", "CPU time in ms", 7, 15000),
        ("Heap size in bytes: 0 out of 12000000", "Heap size in bytes", 0, 12000000),
    ],
)
def test_flow_interview_shapes(
    event_type: str, payload: str, name: str, used: int, limit: int
) -> None:
    record = _interpret(_event(payload, event_type)).records[0]

    assert record.event.details.metrics == (LimitMetric(name, used, limit),)
    assert record.issues == ()


def test_testing_limits_marker_is_complete() -> None:
    record = _interpret(f"{PREFIX}TESTING_LIMITS").records[0]

    assert record.issues == ()
    assert record.disposition is RecordDisposition.INTERPRETED_EVENT
    assert record.event.details.metrics == ()


def test_blocks_around_testing_limits_stay_separate() -> None:
    header = f"{PREFIX}LIMIT_USAGE_FOR_NS|(default)|"

    trace = _interpret(
        header,
        "  Queries: 0 out of 100",
        f"{PREFIX}TESTING_LIMITS",
        "  Queries: 5 out of 100",
        header,
        "  Queries: 1 out of 100",
    )

    measured = [
        (
            record.evidence.source_line_start,
            record.measurement.header_evidence.source_line_start,
            record.measurement.metric.used,
        )
        for record in trace.records
        if record.measurement is not None
    ]
    assert measured == [(2, 1, 0), (6, 5, 1)]
    assert trace.records[3].disposition is RecordDisposition.UNSTRUCTURED


def test_uploads_keep_their_own_evidence_and_no_false_finding() -> None:
    def upload(payload: str) -> io.BytesIO:
        stream = io.BytesIO(f"{_event(payload)}\n".encode())
        stream.name = "inline.log"
        return stream

    report = analyze_sources(
        [
            ("first", upload("Q: 900 out of 1,000")),
            ("second", upload("Q: 95 out of 100")),
            ("third", upload("1 SOQL queries, total 99 out of 100")),
        ]
    )

    assert [
        (finding.code, finding.severity, finding.evidence.source_id)
        for finding in report.findings
    ] == [
        (FindingCode.DOMAIN_VALIDATION_ISSUE, FindingSeverity.WARNING, "first"),
        (FindingCode.HIGH_LIMIT_USAGE, FindingSeverity.WARNING, "second"),
        (FindingCode.DOMAIN_VALIDATION_ISSUE, FindingSeverity.INFO, "third"),
    ]
    assert report.event_counts.incomplete_events == 1


@pytest.mark.parametrize(
    ("first_part", "metric"),
    [
        ("a:b", LimitMetric("a", None, None)),
        ("Q: 95,000 out of 100,000", LimitMetric("Q", None, None)),
        ("Q: 80 out of 100", LimitMetric("Q", 80, 100)),
    ],
)
def test_invalid_namespace_slot_reports_only_the_namespace(
    first_part: str, metric: LimitMetric
) -> None:
    record = _interpret(f"{PREFIX}LIMIT_USAGE_FOR_NS|{first_part}|").records[0]

    assert record.event.details.metrics == (metric,)
    assert _codes(record) == ["INVALID_LIMIT_NAMESPACE"]
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT


def test_parts_after_an_invalid_namespace_slot_are_still_checked() -> None:
    record = _interpret(f"{PREFIX}LIMIT_USAGE_FOR_NS|a:b|Q: 9,0 out of 10").records[0]

    assert _codes(record) == ["INVALID_LIMIT_NAMESPACE", MALFORMED]


@pytest.mark.parametrize(
    ("first_part", "codes", "metrics"),
    [
        ("a:b", [], (LimitMetric("a", None, None),)),
        (": some text", [], ()),
        (
            f"Q: {'7' * 19} out of 100",
            ["LIMIT_VALUE_TOO_LARGE"],
            (LimitMetric("Q", None, 100),),
        ),
        (
            f"Q: 90 out of {'7' * 5000}",
            ["LIMIT_VALUE_TOO_LARGE"],
            (LimitMetric("Q", 90, None),),
        ),
        (f": {'7' * 19}", ["LIMIT_VALUE_TOO_LARGE"], ()),
        (
            "Q: \uff19\uff10 out of 100",
            ["NON_ASCII_LIMIT_VALUE"],
            (LimitMetric("Q", None, 100),),
        ),
        (": \u0663", ["NON_ASCII_LIMIT_VALUE"], ()),
        (
            f"Q: \uff19 out of {'7' * 19}",
            ["LIMIT_VALUE_TOO_LARGE", "NON_ASCII_LIMIT_VALUE"],
            (LimitMetric("Q", None, None),),
        ),
    ],
)
def test_invalid_namespace_slot_keeps_numeric_safety_issues(
    first_part: str, codes: list[str], metrics: tuple[LimitMetric, ...]
) -> None:
    record = _interpret(f"{PREFIX}LIMIT_USAGE_FOR_NS|{first_part}|").records[0]

    assert _codes(record) == ["INVALID_LIMIT_NAMESPACE", *codes]
    assert all(
        issue.severity is FindingSeverity.WARNING
        and issue.evidence == EvidenceRef("inline", 1, 1)
        for issue in record.issues
    )
    assert record.event.details.metrics == metrics
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT


def test_slot_and_later_parts_share_one_issue_per_code() -> None:
    over = "7" * 19

    record = _interpret(
        f"{PREFIX}LIMIT_USAGE_FOR_NS|a:{over}|B: {over}|C: x"
    ).records[0]

    assert _codes(record) == [
        "INVALID_LIMIT_NAMESPACE",
        "LIMIT_VALUE_TOO_LARGE",
        MALFORMED,
    ]
