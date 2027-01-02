"""Local Streamlit presentation for the Salesforce trace analyzer."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
import hashlib

import streamlit as st

from salesforce_automation_trace_analyzer.application import analyze_sources
from salesforce_automation_trace_analyzer.ingestion import IngestionError
from salesforce_automation_trace_analyzer.models import (
    AnalysisReport,
    EventDetails,
    FindingCode,
)
from salesforce_automation_trace_analyzer.reporting import (
    evidence_line_labels,
    group_parser_diagnostics,
    report_to_json,
    report_to_markdown,
)

_REPORT_KEY = "analysis_report"
_ERROR_KEY = "analysis_error"
_SELECTION_KEY = "analysis_selection"


def main() -> None:
    st.set_page_config(
        page_title="Salesforce Automation Trace Analyzer",
        layout="wide",
    )
    st.title("Salesforce Automation Trace Analyzer")
    st.info(
        "Files are processed locally in memory. Reports are not sanitized and "
        "may contain sensitive Salesforce information."
    )

    with st.sidebar:
        st.header("Analyze traces")
        uploads = st.file_uploader(
            "Upload Salesforce trace files",
            type=["log", "txt"],
            accept_multiple_files=True,
        )
        threshold = st.number_input(
            "High governor-limit threshold",
            min_value=0.0,
            max_value=1.0,
            value=0.80,
            step=0.05,
            format="%.2f",
            help="Observed usage ratio at or above this value is highlighted.",
        )
        analyze_clicked = st.button("Analyze", type="primary")
        clear_clicked = st.button("Clear results")
        st.caption(
            "Only .log and .txt files are accepted. Uploaded files are not "
            "written to disk by this application."
        )

    try:
        selection = _selection_signature(uploads, threshold)
        selection_error = None
    except (OSError, TypeError, ValueError, AttributeError) as exc:
        selection = (float(threshold), ())
        selection_error = str(exc)

    if st.session_state.get(_SELECTION_KEY) != selection:
        st.session_state[_SELECTION_KEY] = selection
        st.session_state.pop(_REPORT_KEY, None)
        st.session_state.pop(_ERROR_KEY, None)

    if selection_error is not None:
        st.session_state.pop(_REPORT_KEY, None)
        st.session_state[_ERROR_KEY] = selection_error

    if clear_clicked:
        st.session_state.pop(_REPORT_KEY, None)
        st.session_state.pop(_ERROR_KEY, None)

    if analyze_clicked:
        st.session_state.pop(_REPORT_KEY, None)
        st.session_state.pop(_ERROR_KEY, None)
        if not uploads:
            st.session_state[_ERROR_KEY] = "Select at least one trace file to analyze."
        else:
            sources = [
                (f"upload-{index}", upload)
                for index, upload in enumerate(uploads, start=1)
            ]
            try:
                st.session_state[_REPORT_KEY] = analyze_sources(
                    sources, limit_threshold=threshold
                )
            except (IngestionError, ValueError) as exc:
                st.session_state[_ERROR_KEY] = str(exc)

    error = st.session_state.get(_ERROR_KEY)
    if error:
        st.error("Analysis could not be completed.")
        st.text(error)

    report = st.session_state.get(_REPORT_KEY)
    if isinstance(report, AnalysisReport):
        _render_report(report)
    else:
        st.write("Upload one or more files, then select Analyze to view a report.")


def _render_report(report: AnalysisReport) -> None:
    counts = report.event_counts
    metrics = st.columns(4)
    metrics[0].metric("Sources", len(report.sources))
    metrics[1].metric("Records", counts.total_records)
    metrics[2].metric("Interpreted events", counts.interpreted_events)
    metrics[3].metric("Findings", len(report.findings))

    others = [
        finding
        for finding in report.findings
        if finding.code is not FindingCode.PARSER_DIAGNOSTIC
    ]
    st.subheader("Diagnostic findings")
    if not report.findings:
        st.write("No diagnostic findings were produced.")
    elif not others:
        st.write("No findings other than parser diagnostics.")
    for index, finding in enumerate(others, start=1):
        with st.expander(f"Finding {index}: {finding.code.value}"):
            st.text(f"Code: {finding.code.value}")
            st.text(f"Severity: {finding.severity.value}")
            st.text(f"Evidence status: {finding.evidence_status.value}")
            if finding.evidence is None:
                st.text("Evidence: unavailable")
            else:
                st.text(
                    "Evidence: "
                    f"{finding.evidence.source_id} lines "
                    f"{finding.evidence.source_line_start}-"
                    f"{finding.evidence.source_line_end}"
                )
            st.text(f"Message:\n{finding.message}")

    _render_diagnostic_groups(report)

    with st.expander("Event counts"):
        _render_event_counts(report)
    with st.expander("Failure summary"):
        _render_failures(report)
    with st.expander("Database operations"):
        _render_database(report)
    with st.expander("Governor-limit usage"):
        _render_limits(report)
    with st.expander("Execution context"):
        _render_context(report)

    st.subheader("Timeline by source")
    for source_timeline in report.timeline.sources:
        st.text(
            f"Source: {source_timeline.source.source_id} | "
            f"Filename: {source_timeline.source.filename or 'unknown'}"
        )
        if not source_timeline.entries:
            st.text("No timeline entries.")
            continue
        for entry in source_timeline.entries:
            event_type = entry.event_type or "unknown"
            timestamp = "unknown"
            if entry.timestamp is not None:
                timestamp = entry.timestamp.raw_text
            st.text(
                f"Lines {entry.evidence.source_line_start}-"
                f"{entry.evidence.source_line_end} | "
                f"{entry.disposition} | {event_type} | {timestamp}"
            )
            st.text(f"Details: {_format_event_details(entry.details)}")

    st.subheader("Export")
    st.download_button(
        "Download JSON report",
        data=report_to_json(report),
        file_name="salesforce_trace_report.json",
        mime="application/json",
    )
    st.download_button(
        "Download Markdown report",
        data=report_to_markdown(report),
        file_name="salesforce_trace_report.md",
        mime="text/markdown",
    )


def _render_diagnostic_groups(report: AnalysisReport) -> None:
    groups = group_parser_diagnostics(report.findings)
    if not groups:
        return
    st.subheader("Parser diagnostics")
    for index, group in enumerate(groups, start=1):
        count = len(group.evidence)
        # Expander labels are rendered as Markdown: no source-derived text.
        with st.expander(
            f"Group {index}: {group.severity.value}, "
            f"{count} occurrence{'' if count == 1 else 's'}"
        ):
            st.text(f"Code: {FindingCode.PARSER_DIAGNOSTIC.value}")
            st.text(f"Source: {group.source_id or 'unavailable'}")
            st.text(f"Severity: {group.severity.value}")
            st.text(f"Evidence status: {group.evidence_status.value}")
            st.text(f"Occurrences: {count}")
            st.text(f"Message:\n{group.message}")
            labels = evidence_line_labels(group.evidence)
            rows = "\n".join(
                ", ".join(labels[start:start + 10])
                for start in range(0, len(labels), 10)
            )
            st.text(f"Lines:\n{rows}")


def _render_event_counts(report: AnalysisReport) -> None:
    counts = report.event_counts
    st.text(f"Total records: {counts.total_records}")
    st.text(f"Interpreted events: {counts.interpreted_events}")
    st.text(f"Complete events: {counts.complete_events}")
    st.text(f"Incomplete events: {counts.incomplete_events}")
    _render_counts("Disposition", counts.counts_by_disposition)
    _render_counts("Event type", counts.counts_by_event_type)
    _render_counts("Category", counts.counts_by_category)


def _render_counts(label: str, values: Mapping[str, int]) -> None:
    st.text(f"{label}:")
    for key, value in values.items():
        st.text(f"  {key}: {value}")


def _render_failures(report: AnalysisReport) -> None:
    if not report.failures.observations:
        st.text("No failure observations.")
        return
    for observation in report.failures.observations:
        st.text(
            f"{observation.event_type} | outcome: {observation.outcome.value} | "
            f"{observation.evidence.source_id} lines "
            f"{observation.evidence.source_line_start}-"
            f"{observation.evidence.source_line_end}"
        )
        st.text(f"Message: {observation.message or 'unknown'}")


def _render_database(report: AnalysisReport) -> None:
    if not report.database_operations.observations:
        st.text("No database observations.")
        return
    for observation in report.database_operations.observations:
        st.text(
            f"{observation.event_type} | operation: "
            f"{observation.operation or 'unknown'} | object: "
            f"{observation.object_type or 'unknown'} | rows: "
            f"{observation.rows if observation.rows is not None else 'unknown'} | "
            f"aggregations: {observation.aggregations if observation.aggregations is not None else 'unknown'} | "
            f"{observation.evidence.source_id} lines "
            f"{observation.evidence.source_line_start}-"
            f"{observation.evidence.source_line_end}"
        )
        if observation.query is not None:
            st.text(f"Query/source: {observation.query}")


def _render_limits(report: AnalysisReport) -> None:
    if not report.limit_usage.observations:
        st.text("No governor-limit observations found.")
        return
    for observation in report.limit_usage.observations:
        namespace = ""
        if observation.namespace is not None:
            namespace = f"namespace: {observation.namespace} | "
        for metric in observation.metrics:
            st.text(
                f"{metric.name} | used: "
                f"{metric.used if metric.used is not None else 'unknown'} | limit: "
                f"{metric.limit if metric.limit is not None else 'unknown'} | "
                f"{namespace}"
                f"{observation.evidence.source_id} lines "
                f"{observation.evidence.source_line_start}-"
                f"{observation.evidence.source_line_end}"
            )


def _render_context(report: AnalysisReport) -> None:
    if not report.execution_context.observations:
        st.text("No execution-context observations.")
        return
    for observation in report.execution_context.observations:
        details = observation.details
        st.text(
            f"User ID: {details.user_id or 'unknown'} | "
            f"Username: {details.username or 'unknown'} | "
            f"Timezone: {details.timezone or 'unknown'} | "
            f"Log level: {details.log_level or 'unknown'}"
        )
        st.text(f"Message: {details.message or 'unknown'}")
        st.text(
            f"Evidence: {observation.evidence.source_id} lines "
            f"{observation.evidence.source_line_start}-"
            f"{observation.evidence.source_line_end}"
        )


def _format_event_details(details: EventDetails) -> str:
    if details is None:
        return "unknown"
    if not is_dataclass(details):
        return str(details)
    values = []
    for field in fields(details):
        value = getattr(details, field.name)
        if value is None or value == ():
            continue
        if isinstance(value, tuple):
            value = ", ".join(
                "; ".join(
                    f"{nested_field.name}={getattr(metric, nested_field.name)}"
                    for nested_field in fields(metric)
                )
                for metric in value
            )
        values.append(f"{field.name}={value}")
    return "; ".join(values) if values else "unknown"


def _selection_signature(
    uploads: Sequence[object], threshold: float
) -> tuple[object, ...]:
    return (
        float(threshold),
        tuple(
            (
                str(getattr(upload, "name", "")),
                _uploaded_content_digest(upload),
            )
            for upload in uploads
        ),
    )


def _uploaded_content_digest(upload: object) -> str:
    getvalue = getattr(upload, "getvalue", None)
    if callable(getvalue):
        value = getvalue()
        if isinstance(value, str):
            value = value.encode("utf-8")
        if not isinstance(value, bytes):
            raise TypeError(
                "Uploaded file content must be bytes or str to identify the selection."
            )
        digest = hashlib.sha256(value).hexdigest()
        del value
        return digest

    read = getattr(upload, "read", None)
    tell = getattr(upload, "tell", None)
    seek = getattr(upload, "seek", None)
    if not callable(read) or not callable(tell) or not callable(seek):
        raise ValueError("Uploaded files must be seekable to identify the selection.")

    original_position = tell()
    try:
        seek(0)
        digest = hashlib.sha256()
        while True:
            chunk = read(1024 * 1024)
            if not chunk:
                break
            if isinstance(chunk, str):
                chunk = chunk.encode("utf-8")
            if not isinstance(chunk, bytes):
                raise TypeError(
                    "Uploaded file content must be bytes or str to identify the selection."
                )
            digest.update(chunk)
        return digest.hexdigest()
    finally:
        seek(original_position)


if __name__ == "__main__":
    main()
