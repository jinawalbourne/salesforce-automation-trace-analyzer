from __future__ import annotations

import io
import math
from dataclasses import replace

import pytest

from salesforce_automation_trace_analyzer.diagnostics import diagnose_traces
from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    DomainEvent,
    EvidenceRef,
    EvidenceStatus,
    EventCategory,
    InterpretedTrace,
    LimitMetric,
    LimitUsageDetails,
    RecordDisposition,
    RecordInterpretation,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import parse_log


def _trace(content: str, source_id: str = "source-a") -> InterpretedTrace:
    log = ingest_log(io.BytesIO(content.encode()), filename=f"{source_id}.log")
    return interpret_trace(parse_log(log), source=SourceIdentity(source_id))


def _limit_trace(metric: LimitMetric, source_id: str = "limits") -> InterpretedTrace:
    evidence = EvidenceRef(source_id, 1, 1)
    event = DomainEvent(
        evidence=evidence,
        event_type="LIMIT_USAGE_FOR_NS",
        category=EventCategory.GOVERNOR_LIMIT,
        timestamp=None,
        details=LimitUsageDetails((metric,)),
    )
    record = RecordInterpretation(
        evidence=evidence,
        disposition=RecordDisposition.INTERPRETED_EVENT,
        event=event,
    )
    return InterpretedTrace(SourceIdentity(source_id), (record,))


def _limit_trace_without_evidence(metric: LimitMetric) -> InterpretedTrace:
    event = DomainEvent(
        evidence=None,  # type: ignore[arg-type]
        event_type="LIMIT_USAGE_FOR_NS",
        category=EventCategory.GOVERNOR_LIMIT,
        timestamp=None,
        details=LimitUsageDetails((metric,)),
    )
    record = RecordInterpretation(
        evidence=None,  # type: ignore[arg-type]
        disposition=RecordDisposition.INTERPRETED_EVENT,
        event=event,
    )
    return InterpretedTrace(SourceIdentity("no-evidence"), (record,))


def test_each_parser_diagnostic_and_domain_issue_becomes_one_finding() -> None:
    trace = _trace(
        "17:38:31.0|CUSTOM_EVENT|opaque\n"
        "99:99:99.0|USER_DEBUG|bad clock\n"
        "17:38:31.1|METHOD_ENTRY\n",
        "diagnostics",
    )

    findings = diagnose_traces([trace])

    assert [finding.code.value for finding in findings] == [
        "PARSER_DIAGNOSTIC",
        "PARSER_DIAGNOSTIC",
        "DOMAIN_VALIDATION_ISSUE",
        "INCOMPLETE_EVENT",
    ]
    assert [finding.evidence.source_line_start for finding in findings] == [1, 2, 2, 3]
    assert findings[0].message.startswith("UNKNOWN_EVENT_TYPE:")
    assert findings[1].message.startswith("INVALID_TIMESTAMP:")
    assert findings[2].message.startswith("MALFORMED_PARSER_RECORD:")
    assert findings[3].message.startswith("MISSING_PAYLOAD:")
    assert all(finding.evidence_status is EvidenceStatus.OBSERVED for finding in findings)


def test_same_line_priority_is_parser_then_validation_then_event_then_limit() -> None:
    trace = _trace(
        "17:38:31.0||missing identifier\n"
        "17:38:31.1|FATAL_ERROR|System.Exception: failed\n"
        "17:38:31.2|LIMIT_USAGE_FOR_NS|(default)|Queries: 80 out of 100\n"
    )

    findings = diagnose_traces([trace])

    assert [finding.code.value for finding in findings] == [
        "PARSER_DIAGNOSTIC",
        "DOMAIN_VALIDATION_ISSUE",
        "EXPLICIT_FATAL_ERROR",
        "HIGH_LIMIT_USAGE",
    ]
    assert [finding.evidence.source_line_start for finding in findings] == [1, 1, 2, 3]


def test_identical_parser_diagnostics_are_not_deduplicated() -> None:
    trace = _trace("17:38:31.0|CUSTOM_EVENT|opaque\n")
    duplicated = replace(trace, diagnostics=trace.diagnostics + trace.diagnostics)

    findings = diagnose_traces([duplicated])

    assert len(findings) == 2
    assert all(finding.code.value == "PARSER_DIAGNOSTIC" for finding in findings)


def test_explicit_failures_keep_observed_semantics_without_transaction_claims() -> None:
    trace = _trace(
        "17:38:31.0|EXCEPTION_THROWN|System.Exception: observed\n"
        "17:38:31.1|FATAL_ERROR|System.Exception: fatal\n"
        "17:38:31.2|FLOW_ELEMENT_FAULT|id|Screen|fault\n",
        "failures",
    )

    findings = diagnose_traces([trace])

    assert [finding.code.value for finding in findings] == [
        "EXPLICIT_EXCEPTION",
        "EXPLICIT_FATAL_ERROR",
        "FLOW_ELEMENT_FAILURE",
    ]
    assert all(finding.evidence_status is EvidenceStatus.OBSERVED for finding in findings)
    assert "execution outcome is unknown" in findings[0].message
    assert "transaction" not in " ".join(finding.message.lower() for finding in findings)


def test_high_limit_usage_is_inferred_and_preserves_observed_values() -> None:
    findings = diagnose_traces(
        [_limit_trace(LimitMetric("SOQL queries", used=80, limit=100))]
    )

    assert len(findings) == 1
    assert findings[0].code.value == "HIGH_LIMIT_USAGE"
    assert findings[0].evidence_status is EvidenceStatus.INFERRED
    assert "80/100" in findings[0].message
    assert "80.0%" in findings[0].message


@pytest.mark.parametrize(
    "metric",
    [
        LimitMetric("queries", used=None, limit=100),
        LimitMetric("queries", used=True, limit=100),
        LimitMetric("queries", used=-1, limit=100),
        LimitMetric("queries", used=1, limit=None),
        LimitMetric("queries", used=1, limit=True),
        LimitMetric("queries", used=1, limit=0),
    ],
)
def test_invalid_or_missing_limit_metrics_do_not_produce_findings(
    metric: LimitMetric,
) -> None:
    assert diagnose_traces([_limit_trace(metric)]) == ()


@pytest.mark.parametrize("threshold", [-0.01, 1.01, math.nan, math.inf, -math.inf, True, "0.8"])
def test_invalid_limit_thresholds_are_rejected(threshold: object) -> None:
    with pytest.raises(ValueError, match="limit_threshold"):
        diagnose_traces([], limit_threshold=threshold)  # type: ignore[arg-type]


def test_threshold_is_inclusive_and_source_order_is_preserved() -> None:
    first = _limit_trace(LimitMetric("queries", used=80, limit=100), "first")
    second = _limit_trace(LimitMetric("queries", used=90, limit=100), "second")

    findings = diagnose_traces([first, second])

    assert [finding.evidence.source_id for finding in findings] == ["first", "second"]


def test_zero_threshold_accepts_zero_usage_as_an_inferred_finding() -> None:
    findings = diagnose_traces(
        [_limit_trace(LimitMetric("queries", used=0, limit=100))],
        limit_threshold=0.0,
    )

    assert len(findings) == 1
    assert findings[0].evidence_status is EvidenceStatus.INFERRED
    assert "0/100" in findings[0].message


def test_full_threshold_rejects_below_full_usage() -> None:
    findings = diagnose_traces(
        [_limit_trace(LimitMetric("queries", used=99, limit=100))],
        limit_threshold=1.0,
    )

    assert findings == ()


def test_full_threshold_accepts_full_usage() -> None:
    findings = diagnose_traces(
        [_limit_trace(LimitMetric("queries", used=100, limit=100))],
        limit_threshold=1.0,
    )

    assert len(findings) == 1
    assert findings[0].evidence_status is EvidenceStatus.INFERRED
    assert "100/100" in findings[0].message


def test_missing_limit_evidence_does_not_produce_a_finding() -> None:
    findings = diagnose_traces(
        [_limit_trace_without_evidence(LimitMetric("queries", used=80, limit=100))]
    )

    assert findings == ()


def test_diagnosis_is_deterministic_across_repeated_execution() -> None:
    trace = _trace(
        "17:38:31.0||missing identifier\n"
        "17:38:31.1|FATAL_ERROR|System.Exception: failed\n"
        "17:38:31.2|LIMIT_USAGE_FOR_NS|(default)|Queries: 80 out of 100\n"
    )

    first = diagnose_traces([trace])
    second = diagnose_traces([trace])

    assert first == second
    assert [finding.code.value for finding in first] == [
        "PARSER_DIAGNOSTIC",
        "DOMAIN_VALIDATION_ISSUE",
        "EXPLICIT_FATAL_ERROR",
        "HIGH_LIMIT_USAGE",
    ]


def test_platform_event_activity_does_not_create_a_dedicated_finding() -> None:
    trace = _trace("17:38:31.0|EVENT_SERVICE_PUB_BEGIN|PlatformEvent__e\n")

    assert diagnose_traces([trace]) == ()


def test_duplicate_source_ids_are_rejected() -> None:
    first = _trace("17:38:31.0|EXECUTION_STARTED\n", "same")
    second = _trace("17:38:31.1|EXECUTION_FINISHED\n", "same")

    with pytest.raises(ValueError, match="Duplicate source ID"):
        diagnose_traces([first, second])
