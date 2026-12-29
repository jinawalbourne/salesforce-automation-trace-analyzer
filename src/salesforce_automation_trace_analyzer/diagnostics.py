"""Evidence-backed diagnostic findings over interpreted Salesforce traces."""

from __future__ import annotations

import math
from collections.abc import Sequence
from numbers import Real

from .analysis import summarize_failures, summarize_limit_usage
from .models import (
    AnalysisFinding,
    DiagnosticSeverity,
    DomainValidationIssue,
    EvidenceStatus,
    FindingCode,
    FindingSeverity,
    InterpretedTrace,
    LimitUsageObservation,
)

_FindingSortKey = tuple[int, int, int, int, AnalysisFinding]


def diagnose_traces(
    traces: Sequence[InterpretedTrace], *, limit_threshold: float = 0.80
) -> tuple[AnalysisFinding, ...]:
    """Generate deterministic, evidence-backed findings without inference chains.

    Sources are processed in caller order. Findings are finally ordered by
    source order, physical line, and same-line priority. No content-based
    deduplication is performed; every source diagnostic and validation issue is
    emitted exactly once.
    """

    threshold = _validate_threshold(limit_threshold)
    source_positions = _validate_sources(traces)
    pending: list[_FindingSortKey] = []
    sequence = 0

    for source_position, trace in enumerate(traces):
        for diagnostic in trace.diagnostics:
            finding = AnalysisFinding(
                code=FindingCode.PARSER_DIAGNOSTIC,
                evidence=diagnostic.evidence,
                message=f"{diagnostic.code}: {diagnostic.message}",
                severity=_finding_severity(diagnostic.severity),
                evidence_status=EvidenceStatus.OBSERVED,
            )
            sequence = _queue(
                pending, source_position, diagnostic.evidence.source_line_start,
                0, sequence, finding
            )

        for record in trace.records:
            for issue in record.issues:
                finding = _validation_finding(issue)
                sequence = _queue(
                    pending, source_position, issue.evidence.source_line_start,
                    1, sequence, finding
                )

    for observation in summarize_failures(traces).observations:
        code, severity = _failure_finding_attributes(observation.event_type)
        finding = AnalysisFinding(
            code=code,
            evidence=observation.evidence,
            message=_failure_message(observation.event_type, observation.message),
            severity=severity,
            evidence_status=EvidenceStatus.OBSERVED,
        )
        sequence = _queue(
            pending,
            source_positions[observation.evidence.source_id],
            observation.evidence.source_line_start,
            2,
            sequence,
            finding,
        )

    for observation in summarize_limit_usage(traces).observations:
        for metric in observation.metrics:
            if not _valid_limit_metric(observation, metric.used, metric.limit):
                continue
            assert metric.used is not None
            assert metric.limit is not None
            ratio = metric.used / metric.limit
            if ratio < threshold:
                continue
            finding = AnalysisFinding(
                code=FindingCode.HIGH_LIMIT_USAGE,
                evidence=observation.evidence,
                message=(
                    f"{metric.name}: observed usage {metric.used}/{metric.limit} "
                    f"({ratio:.1%}) meets the configured {threshold:.1%} threshold."
                ),
                severity=FindingSeverity.WARNING,
                evidence_status=EvidenceStatus.INFERRED,
            )
            sequence = _queue(
                pending,
                source_positions[observation.evidence.source_id],
                observation.evidence.source_line_start,
                3,
                sequence,
                finding,
            )

    pending.sort(key=lambda item: item[:4])
    return tuple(item[4] for item in pending)


def _validate_sources(traces: Sequence[InterpretedTrace]) -> dict[str, int]:
    positions: dict[str, int] = {}
    for position, trace in enumerate(traces):
        source_id = trace.source.source_id
        if source_id in positions:
            raise ValueError(f"Duplicate source ID: {source_id!r}")
        positions[source_id] = position
    return positions


def _validate_threshold(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("limit_threshold must be a finite number from 0.0 to 1.0")
    threshold = float(value)
    if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise ValueError("limit_threshold must be a finite number from 0.0 to 1.0")
    return threshold


def _finding_severity(severity: DiagnosticSeverity) -> FindingSeverity:
    if severity is DiagnosticSeverity.INFO:
        return FindingSeverity.INFO
    if severity is DiagnosticSeverity.WARNING:
        return FindingSeverity.WARNING
    raise ValueError(f"Unsupported diagnostic severity: {severity!r}")


def _validation_finding(issue: DomainValidationIssue) -> AnalysisFinding:
    code = (
        FindingCode.INCOMPLETE_EVENT
        if issue.code == "MISSING_PAYLOAD"
        else FindingCode.DOMAIN_VALIDATION_ISSUE
    )
    return AnalysisFinding(
        code=code,
        evidence=issue.evidence,
        message=f"{issue.code}: {issue.message}",
        severity=issue.severity,
        evidence_status=EvidenceStatus.OBSERVED,
    )


def _failure_finding_attributes(event_type: str) -> tuple[FindingCode, FindingSeverity]:
    if event_type == "EXCEPTION_THROWN":
        return FindingCode.EXPLICIT_EXCEPTION, FindingSeverity.WARNING
    if event_type == "FATAL_ERROR":
        return FindingCode.EXPLICIT_FATAL_ERROR, FindingSeverity.ERROR
    return FindingCode.FLOW_ELEMENT_FAILURE, FindingSeverity.WARNING


def _failure_message(event_type: str, message: str | None) -> str:
    detail = f": {message}" if message else ""
    if event_type == "EXCEPTION_THROWN":
        return f"Explicit exception observed{detail}; execution outcome is unknown."
    if event_type == "FATAL_ERROR":
        return f"Explicit fatal error observed{detail}."
    return f"Flow element failure observed for {event_type}{detail}."


def _valid_limit_metric(
    observation: LimitUsageObservation, used: int | None, limit: int | None
) -> bool:
    return (
        observation.evidence is not None
        and isinstance(used, int)
        and not isinstance(used, bool)
        and used >= 0
        and isinstance(limit, int)
        and not isinstance(limit, bool)
        and limit > 0
    )


def _queue(
    pending: list[_FindingSortKey],
    source_position: int,
    line_start: int,
    priority: int,
    sequence: int,
    finding: AnalysisFinding,
) -> int:
    pending.append((source_position, line_start, priority, sequence, finding))
    return sequence + 1
