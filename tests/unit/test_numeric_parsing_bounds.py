"""Bounded numeric conversion in debug logs (ADR 0011).

All log content here is invented.
"""

from __future__ import annotations

import io
import sys

import pytest

from salesforce_automation_trace_analyzer.application import analyze_sources
from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    EvidenceRef,
    FindingCode,
    FindingSeverity,
    LimitMetric,
    RecordDisposition,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import (
    DiagnosticSeverity,
    ParsedTrace,
    RecordClassification,
    parse_log,
)
from salesforce_automation_trace_analyzer.reporting import (
    report_to_json,
    report_to_markdown,
)

AT_BOUND = "9" * 18
OVER = "7" * 19
HUGE = "7" * 5000
PREFIX = "10:00:00.1|"
LIMIT_EVENTS = (
    "LIMIT_USAGE_FOR_NS",
    "FLOW_ELEMENT_LIMIT_USAGE",
    "FLOW_START_INTERVIEW_LIMIT_USAGE",
    "FLOW_INTERVIEW_FINISHED_LIMIT_USAGE",
    "TESTING_LIMITS",
)


def _line(event_type: str, metrics: str) -> str:
    namespace = "(default)|" if event_type == "LIMIT_USAGE_FOR_NS" else ""
    return f"{PREFIX}{event_type}|{namespace}{metrics}\n"


def _parse(content: str) -> ParsedTrace:
    return parse_log(ingest_log(io.BytesIO(content.encode()), filename="n.log"))


def _interpret(content: str):
    return interpret_trace(_parse(content), source=SourceIdentity("n"))


@pytest.mark.parametrize("event_type", LIMIT_EVENTS)
@pytest.mark.parametrize(
    ("numbers", "used", "limit"),
    [
        (f"{OVER} out of 100", None, 100),
        (f"90 out of {OVER}", 90, None),
        (f"{OVER} out of {OVER}", None, None),
        (f"{HUGE} out of {HUGE}", None, None),
        (f"{'0' * 18}1 out of 100", None, 100),
    ],
    ids=["used", "limit", "both", "huge", "leading-zeros"],
)
def test_over_long_inline_value_is_unknown_in_its_own_position(
    event_type: str, numbers: str, used: int | None, limit: int | None
) -> None:
    trace = _interpret(_line(event_type, f"Queries: {numbers}"))
    record = trace.records[0]

    assert record.event.details.metrics == (LimitMetric("Queries", used, limit),)
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT
    (issue,) = record.issues
    assert issue.code == "LIMIT_VALUE_TOO_LARGE"
    assert issue.severity is FindingSeverity.WARNING
    assert issue.evidence == EvidenceRef("n", 1, 1)
    assert "Queries" not in issue.message
    assert not any(character.isdigit() for character in issue.message)


@pytest.mark.parametrize("event_type", LIMIT_EVENTS)
def test_inline_values_of_18_digits_are_read(event_type: str) -> None:
    record = _interpret(
        _line(event_type, f"Queries: {AT_BOUND} out of {'0' * 17}5")
    ).records[0]

    assert record.event.details.metrics == (
        LimitMetric("Queries", int(AT_BOUND), 5),
    )
    assert record.disposition is RecordDisposition.INTERPRETED_EVENT
    assert record.issues == ()


def test_one_issue_per_line_even_with_several_over_long_metrics() -> None:
    record = _interpret(
        _line("TESTING_LIMITS", f"A: {OVER} out of {OVER}|B: 1 out of {OVER}")
    ).records[0]

    assert record.event.details.metrics == (
        LimitMetric("A", None, None),
        LimitMetric("B", 1, None),
    )
    assert [issue.code for issue in record.issues] == ["LIMIT_VALUE_TOO_LARGE"]


def test_unused_extra_numbers_are_ignored_with_an_info_notice() -> None:
    record = _interpret(
        _line("TESTING_LIMITS", f"Queries: 90 out of 100 and {HUGE}")
    ).records[0]

    assert record.event.details.metrics == (LimitMetric("Queries", 90, 100),)
    assert [(issue.code, issue.severity) for issue in record.issues] == [
        ("UNRECOGNIZED_LIMIT_SUFFIX", FindingSeverity.INFO)
    ]


def test_over_long_value_produces_no_threshold_finding() -> None:
    report = analyze_sources(
        [("n", _upload(_line("TESTING_LIMITS", f"Queries: {HUGE} out of 1")))]
    )

    assert [finding.code for finding in report.findings] == [
        FindingCode.DOMAIN_VALIDATION_ISSUE
    ]
    assert report.limit_usage.observations[0].metrics == (
        LimitMetric("Queries", None, 1),
    )
    assert "used: unknown; limit: 1;" in report_to_markdown(report)


@pytest.mark.parametrize(
    ("body", "classification", "codes"),
    [
        ("EXECUTION_STARTED", RecordClassification.RECOGNIZED, []),
        ("NOT_REGISTERED", RecordClassification.UNKNOWN_EVENT, ["UNKNOWN_EVENT_TYPE"]),
        ("", RecordClassification.MALFORMED, ["MISSING_EVENT_IDENTIFIER"]),
        ("bad name", RecordClassification.MALFORMED, ["INVALID_EVENT_IDENTIFIER"]),
    ],
)
@pytest.mark.parametrize(
    "elapsed",
    [OVER, HUGE, "９" * 18, "９" * 19, "١٢", "4٢"],
    ids=["19", "5000", "full-width-18", "full-width-19", "arabic-indic", "mixed"],
)
def test_unreadable_elapsed_value_keeps_the_line(
    body: str,
    classification: RecordClassification,
    codes: list[str],
    elapsed: str,
) -> None:
    line = f"10:00:00.5 ({elapsed})|{body}\n"

    parsed = _parse(line)

    record = parsed.records[0]
    assert record.classification is classification
    assert record.raw_text == line
    assert record.timestamp.raw_text == f"10:00:00.5 ({elapsed})"
    assert record.timestamp.local_time.isoformat() == "10:00:00.500000"
    assert record.timestamp.elapsed_nanoseconds is None
    assert [item.code for item in parsed.diagnostics] == [
        "INVALID_ELAPSED_TIME",
        *codes,
    ]
    diagnostic = parsed.diagnostics[0]
    assert diagnostic.severity is DiagnosticSeverity.WARNING
    assert (diagnostic.source_line_start, diagnostic.source_line_end) == (1, 1)
    assert elapsed not in diagnostic.message


def test_elapsed_value_of_18_digits_is_read() -> None:
    parsed = _parse(f"10:00:00.1 ({AT_BOUND})|EXECUTION_STARTED\n")

    assert parsed.records[0].timestamp.elapsed_nanoseconds == int(AT_BOUND)
    assert parsed.diagnostics == ()


def test_invalid_clock_time_stays_malformed_and_reports_both_problems() -> None:
    parsed = _parse(f"99:00:00.1 ({OVER})|EXECUTION_STARTED\n")

    assert parsed.records[0].classification is RecordClassification.MALFORMED
    assert [item.code for item in parsed.diagnostics] == [
        "INVALID_TIMESTAMP",
        "INVALID_ELAPSED_TIME",
    ]


def _upload(content: str) -> io.BytesIO:
    stream = io.BytesIO(content.encode())
    stream.name = "n.log"
    return stream


@pytest.mark.parametrize(
    ("bad_line", "finding_code", "diagnostic"),
    [
        (
            _line("TESTING_LIMITS", f"Q: {HUGE} out of 1"),
            FindingCode.DOMAIN_VALIDATION_ISSUE,
            "LIMIT_VALUE_TOO_LARGE",
        ),
        (
            _line("TESTING_LIMITS", f"Q: {'7' * 400} out of 1"),
            FindingCode.DOMAIN_VALIDATION_ISSUE,
            "LIMIT_VALUE_TOO_LARGE",
        ),
        (
            _line("TESTING_LIMITS", "Q: ９０ out of 1"),
            FindingCode.DOMAIN_VALIDATION_ISSUE,
            "NON_ASCII_LIMIT_VALUE",
        ),
        (
            f"10:00:00.1 ({HUGE})|EXECUTION_STARTED\n",
            FindingCode.PARSER_DIAGNOSTIC,
            "INVALID_ELAPSED_TIME",
        ),
        (
            f"10:00:00.1 ({HUGE})|bad name\n",
            FindingCode.PARSER_DIAGNOSTIC,
            "INVALID_ELAPSED_TIME",
        ),
    ],
    ids=["conversion", "ratio", "non-ascii", "elapsed", "elapsed-invalid-name"],
)
def test_one_bad_line_does_not_lose_other_lines_or_files(
    bad_line: str, finding_code: FindingCode, diagnostic: str
) -> None:
    report = analyze_sources(
        [
            ("good", _upload(_line("TESTING_LIMITS", "Queries: 9 out of 10"))),
            ("bad", _upload(bad_line + _line("TESTING_LIMITS", "Rows: 9 out of 10"))),
        ]
    )

    assert [source.source_id for source in report.sources] == ["good", "bad"]
    assert [
        finding.evidence
        for finding in report.findings
        if finding.code is FindingCode.HIGH_LIMIT_USAGE
    ] == [EvidenceRef("good", 1, 1), EvidenceRef("bad", 2, 2)]
    (warning,) = [
        finding
        for finding in report.findings
        if finding.message.startswith(f"{diagnostic}: ")
    ]
    assert warning.code is finding_code
    assert warning.severity is FindingSeverity.WARNING
    assert warning.evidence == EvidenceRef("bad", 1, 1)
    assert all(
        finding.evidence.source_id == "bad"
        for finding in report.findings
        if finding.code is not FindingCode.HIGH_LIMIT_USAGE
    )
    report_to_json(report)
    report_to_markdown(report)


def test_results_do_not_depend_on_the_interpreter_digit_limit() -> None:
    long_run = "7" * 1000
    content = (
        f"10:00:00.1 ({long_run})|EXECUTION_STARTED\n"
        + _line("TESTING_LIMITS", f"Q: {long_run} out of {AT_BOUND}")
        + _line("LIMIT_USAGE_FOR_NS", "")
        + f"  Q: {AT_BOUND} out of {AT_BOUND}\n"
    )
    original = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(640)
        report = analyze_sources([("n", _upload(content))])
    finally:
        sys.set_int_max_str_digits(original)

    assert report.parser_diagnostic_count == 1
    assert [item.metrics[0] for item in report.limit_usage.observations] == [
        LimitMetric("Q", None, int(AT_BOUND)),
        LimitMetric("Q", int(AT_BOUND), int(AT_BOUND)),
    ]


def test_over_long_inline_value_still_opens_the_measurement_block() -> None:
    content = (
        _line("LIMIT_USAGE_FOR_NS", f"Queries: {HUGE} out of 100")
        + "  Rows: 9 out of 10\n  Statements: 1 out of 150\n"
    )

    trace = _interpret(content)
    header, first, second = trace.records

    assert header.disposition is RecordDisposition.INCOMPLETE_EVENT
    assert header.event.details.namespace == "(default)"
    assert [first.measurement.metric, second.measurement.metric] == [
        LimitMetric("Rows", 9, 10),
        LimitMetric("Statements", 1, 150),
    ]
    assert first.measurement.header_evidence == header.evidence
    assert first.issues == second.issues == ()


@pytest.mark.parametrize("event_type", LIMIT_EVENTS)
@pytest.mark.parametrize(
    ("numbers", "used", "limit"),
    [
        ("９０ out of 100", None, 100),
        ("90 out of １００", 90, None),
        ("9９ out of 100", None, 100),
        ("９9 out of 100", None, 100),
        ("90 out of 1٠0", 90, None),
        ("٩٠ out of 100", None, 100),
        (f"{'９' * 18} out of 100", None, 100),
        (f"100 out of {'９' * 19}", 100, None),
        ("９０ out of １００", None, None),
    ],
    ids=[
        "full-width-used",
        "full-width-limit",
        "mixed-ascii-first",
        "mixed-unicode-first",
        "mixed-limit",
        "arabic-indic",
        "full-width-18",
        "full-width-19",
        "both",
    ],
)
def test_non_ascii_inline_value_is_unknown_in_its_own_position(
    event_type: str, numbers: str, used: int | None, limit: int | None
) -> None:
    record = _interpret(_line(event_type, f"Queries: {numbers}")).records[0]

    assert record.event.details.metrics == (LimitMetric("Queries", used, limit),)
    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT
    (issue,) = record.issues
    assert issue.code == "NON_ASCII_LIMIT_VALUE"
    assert issue.severity is FindingSeverity.WARNING
    assert issue.evidence == EvidenceRef("n", 1, 1)
    assert "Queries" not in issue.message
    assert not any(character.isdigit() for character in issue.message)


def test_each_reason_is_reported_once_per_line() -> None:
    record = _interpret(
        _line("TESTING_LIMITS", f"A: ９ out of ９|B: {OVER} out of ٩|C: 1 out of {OVER}")
    ).records[0]

    assert record.event.details.metrics == (
        LimitMetric("A", None, None),
        LimitMetric("B", None, None),
        LimitMetric("C", 1, None),
    )
    assert [issue.code for issue in record.issues] == [
        "LIMIT_VALUE_TOO_LARGE",
        "NON_ASCII_LIMIT_VALUE",
    ]


def test_unused_non_ascii_numbers_are_ignored_with_an_info_notice() -> None:
    record = _interpret(_line("TESTING_LIMITS", "Q: 90 out of 100 and ９９")).records[0]

    assert record.event.details.metrics == (LimitMetric("Q", 90, 100),)
    assert [(issue.code, issue.severity) for issue in record.issues] == [
        ("UNRECOGNIZED_LIMIT_SUFFIX", FindingSeverity.INFO)
    ]
