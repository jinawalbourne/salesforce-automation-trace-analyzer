"""Analysis and reporting of governor-limit blocks (ADR 0010).

All log content here is invented.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.application import analyze_sources
from salesforce_automation_trace_analyzer.models import (
    AnalysisReport,
    EvidenceRef,
    EvidenceStatus,
    FindingCode,
    FindingSeverity,
    LimitUsageObservation,
)
from salesforce_automation_trace_analyzer.reporting import (
    report_to_dict,
    report_to_markdown,
)

FIXTURE = (
    Path(__file__).parents[1] / "fixtures" / "salesforce" / "governor_limit_blocks.log"
)
HEADER = "10:00:00.1|LIMIT_USAGE_FOR_NS|(default)|"
EMPTY_STATE = "- No governor-limit observations found."


def _report(*lines: str, threshold: float = 0.80) -> AnalysisReport:
    stream = io.BytesIO("".join(f"{line}\n" for line in lines).encode("utf-8"))
    stream.name = "limits.log"
    return analyze_sources([("first", stream)], limit_threshold=threshold)


def _limit_section(markdown: str) -> list[str]:
    after_heading = markdown.split("## Governor-limit summary\n", 1)[1]
    section = after_heading.split("\n## ", 1)[0]
    return [line for line in section.split("\n") if line]


def _high_usage(report: AnalysisReport) -> list[tuple[int, str]]:
    return [
        (finding.evidence.source_line_start, finding.message)
        for finding in report.findings
        if finding.code is FindingCode.HIGH_LIMIT_USAGE
    ]


def test_fixture_is_analyzed_end_to_end() -> None:
    report = analyze_sources([("first", FIXTURE)])

    assert [
        (
            item.evidence.source_line_start,
            item.header_evidence.source_line_start,
            item.namespace,
            item.metrics[0].name,
            item.metrics[0].used,
            item.metrics[0].limit,
        )
        for item in report.limit_usage.observations
    ] == [
        (5, 4, "(default)", "Number of SOQL queries", 87, 100),
        (6, 4, "(default)", "Number of query rows", 12, 50000),
        (7, 4, "(default)", "Number of DML statements", 2, 150),
        (8, 4, "(default)", "Maximum CPU time", 431, 10000),
        (11, 10, "invented_ns", "Number of SOQL queries", 3, 100),
        (12, 10, "invented_ns", "Some Future Metric", 4, 5),
        (13, 10, "invented_ns", "Unused allowance", 0, 0),
    ]
    assert report.parser_diagnostic_count == 0
    assert report.domain_validation_issue_count == 0
    assert report.event_counts.total_records == 17
    assert dict(report.event_counts.counts_by_disposition) == {
        "INTERPRETED_EVENT": 6,
        "LIMIT_MEASUREMENT": 7,
        "UNSTRUCTURED": 4,
    }


def test_findings_keep_their_wording_and_point_at_the_measurement_line() -> None:
    report = analyze_sources([("first", FIXTURE)])

    assert _high_usage(report) == [
        (
            5,
            "Number of SOQL queries: observed usage 87/100 (87.0%) meets the "
            "configured 80.0% threshold.",
        ),
        (
            12,
            "Some Future Metric: observed usage 4/5 (80.0%) meets the configured "
            "80.0% threshold.",
        ),
    ]
    assert len(report.findings) == 2
    assert all(
        finding.severity is FindingSeverity.WARNING
        and finding.evidence_status is EvidenceStatus.INFERRED
        for finding in report.findings
    )


@pytest.mark.parametrize(
    ("used", "limit", "threshold", "expected"),
    [
        (79, 100, 0.80, 0),
        (80, 100, 0.80, 1),
        (50, 100, 0.50, 1),
        (101, 100, 1.0, 1),
        (0, 0, 0.0, 0),
        (5, 0, 0.0, 0),
    ],
)
def test_threshold_rules_apply_to_measurements(
    used: int, limit: int, threshold: float, expected: int
) -> None:
    report = _report(HEADER, f"  Anything: {used} out of {limit}", threshold=threshold)

    assert len(_high_usage(report)) == expected
    assert report.limit_usage.observations[0].metrics[0].limit == limit


def test_inline_metrics_and_measurements_are_both_reported_in_order() -> None:
    report = _report(f"{HEADER}Queries: 80 out of 100", "  Rows: 3 out of 4")

    inline, measured = report.limit_usage.observations
    assert (inline.namespace, inline.header_evidence) == ("(default)", None)
    assert inline.evidence == EvidenceRef("first", 1, 1)
    assert measured.header_evidence == EvidenceRef("first", 1, 1)
    assert measured.evidence == EvidenceRef("first", 2, 2)
    assert inline.event_type == measured.event_type == "LIMIT_USAGE_FOR_NS"


def test_inline_metric_without_a_namespace_is_still_reported() -> None:
    report = _report("10:00:00.1|LIMIT_USAGE_FOR_NS|Queries: 80 out of 100")

    observation = report.limit_usage.observations[0]
    assert observation.namespace is None
    assert _limit_section(report_to_markdown(report)) == [
        "- Queries; used: 80; limit: 100; event: LIMIT\\_USAGE\\_FOR\\_NS; "
        "evidence: first lines 1-1"
    ]
    assert [finding.code for finding in report.findings] == [
        FindingCode.DOMAIN_VALIDATION_ISSUE,
        FindingCode.HIGH_LIMIT_USAGE,
    ]
    assert report.findings[0].severity is FindingSeverity.WARNING


def test_repeated_observations_are_never_merged() -> None:
    block = (HEADER, "  Queries: 90 out of 100", "")

    report = _report(*block, *block)

    assert [item.evidence.source_line_start for item in report.limit_usage.observations] == [2, 5]
    assert [line for line, _ in _high_usage(report)] == [2, 5]


def test_events_without_metrics_create_no_observation() -> None:
    report = _report(
        "10:00:00.0|CUMULATIVE_LIMIT_USAGE",
        HEADER,
        "10:00:00.2|CUMULATIVE_LIMIT_USAGE_END",
        "10:00:00.3|FLOW_ELEMENT_LIMIT_USAGE|301|nothing readable",
        "10:00:00.4|TESTING_LIMITS",
    )

    assert report.limit_usage.observations == ()
    assert report.event_counts.interpreted_events == 5
    assert len(report.timeline.sources[0].entries) == 5
    assert _limit_section(report_to_markdown(report)) == [EMPTY_STATE]


def test_other_limit_events_with_metrics_are_reported_as_before() -> None:
    report = _report("10:00:00.3|FLOW_ELEMENT_LIMIT_USAGE|301|SOQL queries: 1")

    observation = report.limit_usage.observations[0]
    assert isinstance(observation, LimitUsageObservation)
    assert observation.event_type == "FLOW_ELEMENT_LIMIT_USAGE"
    assert (observation.namespace, observation.header_evidence) == (None, None)


def test_unfamiliar_suffix_produces_an_informational_finding() -> None:
    report = _report(HEADER, "  Queries: 1 out of 100 unexpected")

    finding = report.findings[0]
    assert finding.code is FindingCode.DOMAIN_VALIDATION_ISSUE
    assert finding.severity is FindingSeverity.INFO
    assert finding.message.startswith("UNRECOGNIZED_LIMIT_SUFFIX: ")
    assert finding.evidence == EvidenceRef("first", 2, 2)


def test_json_carries_namespace_header_and_disposition_counts() -> None:
    payload = report_to_dict(_report(HEADER, "  Queries: 90 out of 100"))

    assert payload["event_counts"]["counts_by_disposition"] == {
        "INTERPRETED_EVENT": 1,
        "LIMIT_MEASUREMENT": 1,
    }
    assert payload["limit_usage"]["observations"] == [
        {
            "event_type": "LIMIT_USAGE_FOR_NS",
            "evidence": {"source_id": "first", "source_line_end": 2, "source_line_start": 2},
            "header_evidence": {"source_id": "first", "source_line_end": 1, "source_line_start": 1},
            "metrics": [{"limit": 100, "name": "Queries", "used": 90}],
            "namespace": "(default)",
        }
    ]
    assert payload["timeline"]["sources"][0]["entries"][1] == {
        "details": None,
        "disposition": "LIMIT_MEASUREMENT",
        "event_type": None,
        "evidence": {"source_id": "first", "source_line_end": 2, "source_line_start": 2},
        "timestamp": None,
    }


def test_markdown_shows_the_namespace_and_the_measurement_timeline() -> None:
    markdown = report_to_markdown(
        _report("10:00:00.1|LIMIT_USAGE_FOR_NS|invented_ns|", "  Queries: 9 out of 10")
    )

    assert _limit_section(markdown) == [
        "- Queries; used: 9; limit: 10; namespace: invented\\_ns; "
        "event: LIMIT\\_USAGE\\_FOR\\_NS; evidence: first lines 2-2"
    ]
    assert (
        "- lines 2-2; disposition: LIMIT\\_MEASUREMENT; event_type: unknown; "
        "timestamp: unknown; details: unknown"
    ) in markdown
