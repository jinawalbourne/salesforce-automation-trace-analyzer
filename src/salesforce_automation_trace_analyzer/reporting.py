"""Compose and render deterministic reports from existing analysis results."""

from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from datetime import time
from enum import Enum
from collections.abc import Mapping, Sequence

from .analysis import (
    count_events,
    summarize_database_operations,
    summarize_execution_context,
    summarize_failures,
    summarize_limit_usage,
    summarize_timeline,
)
from .diagnostics import diagnose_traces
from .models import (
    AnalysisFinding,
    ApexDetails,
    AnalysisReport,
    DatabaseOperationDetails,
    DiagnosticGroup,
    EventDetails,
    EvidenceRef,
    ExceptionDetails,
    ExecutionContextDetails,
    FindingCode,
    FlowDetails,
    InterpretedTrace,
    LimitUsageDetails,
    PlatformEventDetails,
)


def build_report(
    traces: Sequence[InterpretedTrace], *, limit_threshold: float = 0.80
) -> AnalysisReport:
    """Compose all existing summaries and findings for the supplied sources."""

    traces = tuple(traces)
    report = AnalysisReport(
        sources=tuple(trace.source for trace in traces),
        event_counts=count_events(traces),
        timeline=summarize_timeline(traces),
        failures=summarize_failures(traces),
        database_operations=summarize_database_operations(traces),
        limit_usage=summarize_limit_usage(traces),
        execution_context=summarize_execution_context(traces),
        findings=diagnose_traces(traces, limit_threshold=limit_threshold),
        parser_diagnostic_count=sum(len(trace.diagnostics) for trace in traces),
        domain_validation_issue_count=sum(
            len(trace.issues) for trace in traces
        ),
    )
    return report


def group_parser_diagnostics(
    findings: Sequence[AnalysisFinding],
) -> tuple[DiagnosticGroup, ...]:
    """Group parser diagnostic findings for display, by first occurrence.

    Findings are grouped only when source, severity, evidence status, and message
    are all identical. The input is not modified.
    """

    grouped: dict[tuple, list[EvidenceRef | None]] = {}
    for finding in findings:
        if finding.code is not FindingCode.PARSER_DIAGNOSTIC:
            continue
        source_id = None if finding.evidence is None else finding.evidence.source_id
        key = (source_id, finding.severity, finding.evidence_status, finding.message)
        grouped.setdefault(key, []).append(finding.evidence)
    return tuple(
        DiagnosticGroup(*key, tuple(evidence)) for key, evidence in grouped.items()
    )


def evidence_line_labels(
    evidence: Sequence[EvidenceRef | None],
) -> tuple[str, ...]:
    """Label the lines of references from one source, keeping their order.

    Only adjacent, consecutive single-line references are joined into a range,
    so every reference can be recovered from the labels.
    """

    labels: list[str] = []
    run: tuple[int, int] | None = None

    def close_run() -> None:
        if run is not None:
            start, end = run
            labels.append(str(start) if start == end else f"{start}-{end}")

    for reference in evidence:
        if reference is None or reference.source_line_start != reference.source_line_end:
            close_run()
            run = None
            labels.append(
                "unavailable"
                if reference is None
                else f"span {reference.source_line_start}-{reference.source_line_end}"
            )
            continue
        line = reference.source_line_start
        if run is not None and line == run[1] + 1:
            run = (run[0], line)
        else:
            close_run()
            run = (line, line)
    close_run()
    return tuple(labels)


def report_to_dict(report: AnalysisReport) -> dict[str, object]:
    """Convert a report to JSON-compatible values without implicit coercion."""

    if not isinstance(report, AnalysisReport):
        raise TypeError(
            f"report must be an AnalysisReport, got {type(report).__name__}"
        )
    result = _json_value(report, path="report")
    if not isinstance(result, dict):  # pragma: no cover - guarded by dataclass
        raise TypeError("AnalysisReport did not convert to an object")
    return result


def report_to_json(report: AnalysisReport, *, indent: int = 2) -> str:
    """Serialize a report deterministically as Unicode-preserving JSON."""

    return json.dumps(
        report_to_dict(report),
        indent=indent,
        sort_keys=True,
        ensure_ascii=False,
    )


def report_to_markdown(report: AnalysisReport) -> str:
    """Render a report as deterministic Markdown without raw log excerpts."""

    lines = ["# Salesforce Automation Trace Report", ""]
    lines.extend(_markdown_sources(report))
    lines.extend(_markdown_event_counts(report))
    lines.extend(
        [
            "## Diagnostic coverage",
            "",
            f"- Parser diagnostics: {report.parser_diagnostic_count}",
            f"- Domain validation issues: {report.domain_validation_issue_count}",
            "",
        ]
    )
    lines.extend(_markdown_findings(report))
    lines.extend(_markdown_failures(report))
    lines.extend(_markdown_database(report))
    lines.extend(_markdown_limits(report))
    lines.extend(_markdown_context(report))
    lines.extend(_markdown_timeline(report))
    return "\n".join(lines)


def _json_value(value: object, *, path: str) -> object:
    if isinstance(value, Enum):
        return _json_value(value.value, path=path)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, time):
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _json_value(getattr(value, field.name), path=f"{path}.{field.name}")
            for field in sorted(fields(value), key=lambda item: item.name)
        }
    if isinstance(value, Mapping):
        converted: dict[str, object] = {}
        for key in sorted(value):
            if not isinstance(key, str):
                raise TypeError(
                    f"Unsupported mapping key at {path}: {type(key).__name__}"
                )
            converted[key] = _json_value(value[key], path=f"{path}.{key}")
        return converted
    if isinstance(value, (tuple, list)):
        return [
            _json_value(item, path=f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    raise TypeError(
        f"Unsupported value at {path}: {type(value).__name__}"
    )


def _markdown_sources(report: AnalysisReport) -> list[str]:
    lines = ["## Sources", ""]
    if not report.sources:
        return lines + ["- None", ""]
    for source in report.sources:
        filename = source.filename if source.filename is not None else "unknown"
        lines.append(
            f"- source_id: {_markdown_text(source.source_id)}; "
            f"filename: {_markdown_text(filename)}"
        )
    lines.append("")
    return lines


def _markdown_event_counts(report: AnalysisReport) -> list[str]:
    counts = report.event_counts
    lines = [
        "## Event counts",
        "",
        f"- Total records: {counts.total_records}",
        f"- Interpreted events: {counts.interpreted_events}",
        f"- Complete events: {counts.complete_events}",
        f"- Incomplete events: {counts.incomplete_events}",
        "- By disposition:",
    ]
    lines.extend(
        f"  - {_markdown_text(key)}: {value}"
        for key, value in counts.counts_by_disposition.items()
    )
    lines.append("- By event type:")
    lines.extend(
        f"  - {_markdown_text(key)}: {value}"
        for key, value in counts.counts_by_event_type.items()
    )
    lines.append("- By category:")
    lines.extend(
        f"  - {_markdown_text(key)}: {value}"
        for key, value in counts.counts_by_category.items()
    )
    lines.append("")
    return lines


def _markdown_findings(report: AnalysisReport) -> list[str]:
    lines = ["## Findings", ""]
    if not report.findings:
        return lines + ["- None", ""]
    others = [
        finding
        for finding in report.findings
        if finding.code is not FindingCode.PARSER_DIAGNOSTIC
    ]
    if not others:
        lines.append("- No findings other than parser diagnostics.")
    for finding in others:
        lines.append(
            f"- code: {_markdown_text(finding.code.value)}; "
            f"severity: {_markdown_text(finding.severity.value)}; "
            f"evidence_status: {_markdown_text(finding.evidence_status.value)}; "
            f"source: {_markdown_evidence(finding.evidence)}; "
            f"message: {_markdown_text(finding.message)}"
        )
    lines.append("")
    lines.extend(_markdown_diagnostic_groups(report))
    return lines


def _markdown_diagnostic_groups(report: AnalysisReport) -> list[str]:
    groups = group_parser_diagnostics(report.findings)
    if not groups:
        return []
    lines = ["### Parser diagnostics", ""]
    for group in groups:
        lines.append(
            f"- occurrences: {len(group.evidence)}; "
            f"source: {_markdown_optional(group.source_id)}; "
            f"severity: {_markdown_text(group.severity.value)}; "
            f"evidence_status: {_markdown_text(group.evidence_status.value)}; "
            f"message: {_markdown_text(group.message)}"
        )
        labels = evidence_line_labels(group.evidence)
        lines.extend(
            f"  - lines: {', '.join(labels[start:start + 10])}"
            for start in range(0, len(labels), 10)
        )
    lines.append("")
    return lines


def _markdown_failures(report: AnalysisReport) -> list[str]:
    lines = ["## Failure summary", ""]
    if not report.failures.observations:
        return lines + ["- None", ""]
    for observation in report.failures.observations:
        message = observation.message if observation.message is not None else "unknown"
        lines.append(
            f"- {_markdown_text(observation.event_type)}; "
            f"outcome: {_markdown_text(observation.outcome.value)}; "
            f"evidence: {_markdown_evidence(observation.evidence)}; "
            f"message: {_markdown_text(message)}"
        )
    lines.append("")
    return lines


def _markdown_database(report: AnalysisReport) -> list[str]:
    lines = ["## Database summary", ""]
    if not report.database_operations.observations:
        return lines + ["- None", ""]
    for observation in report.database_operations.observations:
        lines.append(
            f"- {_markdown_text(observation.event_type)}; "
            f"operation: {_markdown_optional(observation.operation)}; "
            f"object_type: {_markdown_optional(observation.object_type)}; "
            f"rows: {_markdown_optional(observation.rows)}; "
            f"duration: {_markdown_optional(observation.explicit_duration)}; "
            f"aggregations: {_markdown_optional(observation.aggregations)}; "
            f"query: {_markdown_optional(observation.query)}; "
            f"evidence: {_markdown_evidence(observation.evidence)}"
        )
    lines.append("")
    return lines


def _markdown_limits(report: AnalysisReport) -> list[str]:
    lines = ["## Governor-limit summary", ""]
    if not report.limit_usage.observations:
        return lines + ["- No governor-limit observations found.", ""]
    for observation in report.limit_usage.observations:
        namespace = ""
        if observation.namespace is not None:
            namespace = f"namespace: {_markdown_text(observation.namespace)}; "
        for metric in observation.metrics:
            lines.append(
                f"- {_markdown_text(metric.name)}; used: "
                f"{_markdown_optional(metric.used)}; limit: "
                f"{_markdown_optional(metric.limit)}; {namespace}event: "
                f"{_markdown_text(observation.event_type)}; evidence: "
                f"{_markdown_evidence(observation.evidence)}"
            )
    lines.append("")
    return lines


def _markdown_context(report: AnalysisReport) -> list[str]:
    lines = ["## Execution-context summary", ""]
    if not report.execution_context.observations:
        return lines + ["- None", ""]
    for observation in report.execution_context.observations:
        details = observation.details
        lines.append(
            f"- user_id: {_markdown_optional(details.user_id)}; "
            f"username: {_markdown_optional(details.username)}; "
            f"timezone: {_markdown_optional(details.timezone)}; "
            f"log_level: {_markdown_optional(details.log_level)}; "
            f"message: {_markdown_optional(details.message)}; "
            f"evidence: {_markdown_evidence(observation.evidence)}"
        )
    lines.append("")
    return lines


def _markdown_timeline(report: AnalysisReport) -> list[str]:
    lines = ["## Timeline", ""]
    if not report.timeline.sources:
        return lines + ["- None", ""]
    for source_timeline in report.timeline.sources:
        lines.append(
            f"### Source {_markdown_text(source_timeline.source.source_id)}"
        )
        lines.append("")
        if not source_timeline.entries:
            lines.append("- None")
            lines.append("")
            continue
        for entry in source_timeline.entries:
            timestamp = "unknown"
            if entry.timestamp is not None:
                local_time = (
                    entry.timestamp.local_time.isoformat()
                    if entry.timestamp.local_time is not None
                    else "unknown"
                )
                timestamp = _markdown_text(
                    f"{entry.timestamp.raw_text} ({local_time})"
                )
            lines.append(
                f"- lines {entry.evidence.source_line_start}-"
                f"{entry.evidence.source_line_end}; "
                f"disposition: {_markdown_text(entry.disposition)}; "
                f"event_type: {_markdown_optional(entry.event_type)}; "
                f"timestamp: {timestamp}; "
                f"details: {_markdown_details(entry.details)}"
            )
        lines.append("")
    return lines


def _markdown_evidence(evidence: EvidenceRef | None) -> str:
    if evidence is None:
        return "unknown"
    return (
        f"{_markdown_text(evidence.source_id)} lines "
        f"{evidence.source_line_start}-{evidence.source_line_end}"
    )


def _markdown_details(details: EventDetails) -> str:
    if details is None:
        return "unknown"
    if isinstance(details, ApexDetails):
        values = (
            ("code_unit", details.code_unit),
            ("method", details.method),
            ("class_id", details.class_id),
            ("type_ref", details.type_ref),
            ("source_line", details.source_line),
        )
    elif isinstance(details, FlowDetails):
        values = (
            ("interview_id", details.interview_id),
            ("flow_name", details.flow_name),
            ("element_type", details.element_type),
            ("element_name", details.element_name),
            ("action_name", details.action_name),
            ("message", details.message),
            ("organization_id", details.organization_id),
            ("definition_id", details.definition_id),
            ("version_id", details.version_id),
        )
    elif isinstance(details, DatabaseOperationDetails):
        values = (
            ("operation", details.operation),
            ("object_type", details.object_type),
            ("rows", details.rows),
            ("explicit_duration", details.explicit_duration),
            ("query", details.query),
            ("aggregations", details.aggregations),
        )
    elif isinstance(details, ExceptionDetails):
        values = (
            ("exception_type", details.exception_type),
            ("message", details.message),
        )
    elif isinstance(details, ExecutionContextDetails):
        values = (
            ("user_id", details.user_id),
            ("username", details.username),
            ("timezone", details.timezone),
            ("log_level", details.log_level),
            ("message", details.message),
        )
    elif isinstance(details, PlatformEventDetails):
        values = (
            ("event_name", details.event_name),
            ("operation", details.operation),
        )
    elif isinstance(details, LimitUsageDetails):
        metrics = ", ".join(
            f"{_markdown_text(metric.name)}="
            f"{_markdown_optional(metric.used)}/"
            f"{_markdown_optional(metric.limit)}"
            for metric in details.metrics
        )
        return f"metrics: {metrics or 'unknown'}"
    else:  # pragma: no cover - EventDetails is a closed type alias
        return "unknown"
    return "; ".join(
        f"{name}: {_markdown_optional(value)}" for name, value in values
    )


def _markdown_optional(value: object | None) -> str:
    return "unknown" if value is None else _markdown_text(str(value))


def _markdown_text(value: str) -> str:
    escaped = value.replace("\r\n", "\n").replace("\r", "\n")
    for character in r"\\`*_{}[]<>#+-.!|~":
        escaped = escaped.replace(character, f"\\{character}")
    return escaped.replace("\n", "<br>")
