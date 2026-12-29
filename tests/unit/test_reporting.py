from __future__ import annotations

import io
import json
from dataclasses import replace

import pytest

from salesforce_automation_trace_analyzer.analysis import (
    count_events,
    summarize_database_operations,
    summarize_execution_context,
    summarize_failures,
    summarize_limit_usage,
    summarize_timeline,
)
from salesforce_automation_trace_analyzer.diagnostics import diagnose_traces
from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    AnalysisFinding,
    EvidenceRef,
    EvidenceStatus,
    FindingCode,
    FindingSeverity,
    InterpretedTrace,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import parse_log
from salesforce_automation_trace_analyzer.reporting import (
    build_report,
    report_to_dict,
    report_to_json,
    report_to_markdown,
)


def _trace(
    content: str, source_id: str, filename: str | None = None
) -> InterpretedTrace:
    log = ingest_log(io.BytesIO(content.encode("utf-8")), filename=f"{source_id}.log")
    return interpret_trace(
        parse_log(log), source=SourceIdentity(source_id, filename)
    )


def _report_traces() -> tuple[InterpretedTrace, ...]:
    return (
        _trace(
            "RAW_REPORT_SENTINEL|must not be included\n"
            "17:38:31.0 (100)|USER_INFO|[EXTERNAL]|005|user-é@example.invalid|(GMT-08:00) PST\n"
            "17:38:31.1 (200)|SOQL_EXECUTE_END|[1]|Rows:2|Duration:4\n"
            "17:38:31.2 (300)|LIMIT_USAGE_FOR_NS|(default)|Queries: 80 out of 100\n"
            "17:38:31.3 (400)|EXCEPTION_THROWN|System.Exception: observed\n",
            "first",
            "first.log",
        ),
        _trace(
            "17:38:30.0|FATAL_ERROR|System.Exception: fatal\n",
            "second",
            None,
        ),
    )


def test_build_report_composes_existing_results_without_reordering() -> None:
    traces = _report_traces()

    report = build_report(traces)

    assert report.sources == tuple(trace.source for trace in traces)
    assert report.event_counts == count_events(traces)
    assert report.timeline == summarize_timeline(traces)
    assert report.failures == summarize_failures(traces)
    assert report.database_operations == summarize_database_operations(traces)
    assert report.limit_usage == summarize_limit_usage(traces)
    assert report.execution_context == summarize_execution_context(traces)
    assert report.findings == diagnose_traces(traces)
    assert report.parser_diagnostic_count == sum(len(trace.diagnostics) for trace in traces)
    assert report.domain_validation_issue_count == sum(
        len(trace.issues) for trace in traces
    )
    assert [source.source_id for source in report.sources] == ["first", "second"]
    assert [source.source.source_id for source in report.timeline.sources] == [
        "first",
        "second",
    ]


def test_json_preserves_enums_tuples_options_timestamps_and_evidence() -> None:
    report = build_report(_report_traces())

    payload = report_to_dict(report)
    serialized = report_to_json(report)
    parsed = json.loads(serialized)

    assert payload == parsed
    assert parsed["sources"][1]["filename"] is None
    assert isinstance(payload["findings"][0]["code"], str)
    assert not isinstance(payload["findings"][0]["code"], FindingCode)
    assert parsed["timeline"]["sources"][0]["entries"][1]["timestamp"][
        "local_time"
    ] == "17:38:31"
    high_limit_finding = next(
        finding
        for finding in parsed["findings"]
        if finding["code"] == FindingCode.HIGH_LIMIT_USAGE.value
    )
    exception_finding = next(
        finding
        for finding in parsed["findings"]
        if finding["code"] == FindingCode.EXPLICIT_EXCEPTION.value
    )
    assert high_limit_finding["evidence"]["source_id"] == "first"
    assert high_limit_finding["evidence"]["source_line_start"] == 4
    assert high_limit_finding["evidence"]["source_line_end"] == 4
    assert high_limit_finding["evidence_status"] == EvidenceStatus.INFERRED.value
    assert "80/100" in high_limit_finding["message"]
    assert exception_finding["evidence_status"] == EvidenceStatus.OBSERVED.value
    assert "user-é@example.invalid" in serialized
    assert serialized == report_to_json(report)
    assert serialized.index('"database_operations"') < serialized.index('"findings"')


def test_json_and_markdown_preserve_structured_event_details() -> None:
    report = build_report(
        (
            _trace(
                "17:38:31.0|CODE_UNIT_STARTED|[EXTERNAL]|Account trigger|__sfdc_trigger/AccountTrigger\n"
                "17:38:31.1|SOQL_EXECUTE_BEGIN|[1]|Aggregations:1|SELECT Id FROM Account\n",
                "details",
            ),
        )
    )

    payload = report_to_dict(report)
    entries = payload["timeline"]["sources"][0]["entries"]
    assert entries[0]["details"]["code_unit"] == "Account trigger"
    assert entries[0]["details"]["type_ref"] == "__sfdc_trigger/AccountTrigger"
    assert entries[0]["evidence"]["source_id"] == "details"
    assert entries[0]["evidence"]["source_line_start"] == 1
    assert entries[1]["details"]["query"] == "SELECT Id FROM Account"
    assert entries[1]["details"]["aggregations"] == 1

    markdown = report_to_markdown(report)
    assert "code_unit: Account trigger" in markdown
    assert "type_ref: \\_\\_sfdc\\_trigger/AccountTrigger" in markdown
    assert "query: SELECT Id FROM Account" in markdown
    assert "aggregations: 1" in markdown


def test_json_and_markdown_preserve_query_with_embedded_pipe() -> None:
    report = build_report(
        (
            _trace(
                "17:38:31.0|SOQL_EXECUTE_BEGIN|[1]|Aggregations:1|SELECT Id FROM Account WHERE Name = 'A|B'\n",
                "query-pipe",
            ),
        )
    )

    payload = report_to_dict(report)
    expected = "SELECT Id FROM Account WHERE Name = 'A|B'"
    assert payload["database_operations"]["observations"][0]["query"] == expected
    assert payload["timeline"]["sources"][0]["entries"][0]["details"]["query"] == expected
    assert "query: SELECT Id FROM Account WHERE Name = 'A\\|B'" in report_to_markdown(
        report
    )


def test_unsupported_report_values_raise_type_error() -> None:
    report = build_report(_report_traces())
    bad_finding = replace(report.findings[0], message=object())
    bad_report = replace(report, findings=(bad_finding,))

    with pytest.raises(TypeError, match="Unsupported value"):
        report_to_dict(bad_report)


def test_markdown_contains_sections_evidence_and_escaped_source_text() -> None:
    traces = (
        _trace(
            "17:38:31.0|FATAL_ERROR|System.Exception: *danger* | [link] `tick`\n",
            "markdown",
            "unsafe|name.log",
        ),
    )
    report = build_report(traces)
    report = replace(
        report,
        findings=(
            AnalysisFinding(
                code=FindingCode.EXPLICIT_FATAL_ERROR,
                evidence=EvidenceRef("markdown", 1, 1),
                message="line one\nline two *danger* | [link] `tick`",
                severity=FindingSeverity.ERROR,
                evidence_status=EvidenceStatus.OBSERVED,
            ),
        ),
    )

    markdown = report_to_markdown(report)

    for heading in (
        "## Sources",
        "## Event counts",
        "## Diagnostic coverage",
        "## Findings",
        "## Failure summary",
        "## Database summary",
        "## Governor-limit summary",
        "## Execution-context summary",
        "## Timeline",
    ):
        assert heading in markdown
    assert "unsafe\\|name\\.log" in markdown
    assert "\\*danger\\*" in markdown
    assert "\\|" in markdown
    assert "\\[link\\]" in markdown
    assert "\\`tick\\`" in markdown
    assert "line one<br>line two" in markdown
    assert "source: markdown lines 1-1" in markdown
    assert "RAW_REPORT_SENTINEL" not in markdown


def test_empty_input_produces_a_valid_empty_report() -> None:
    report = build_report([])

    assert report.sources == ()
    assert report.findings == ()
    assert report.parser_diagnostic_count == 0
    assert report.domain_validation_issue_count == 0
    assert report_to_dict(report)["sources"] == []
    assert "- None" in report_to_markdown(report)


def test_duplicate_sources_and_invalid_threshold_are_rejected() -> None:
    first = _trace("17:38:31.0|EXECUTION_STARTED\n", "same")
    second = _trace("17:38:31.1|EXECUTION_FINISHED\n", "same")

    with pytest.raises(ValueError, match="Duplicate source ID"):
        build_report([first, second])
    with pytest.raises(ValueError, match="limit_threshold"):
        build_report([first], limit_threshold=1.5)


def test_reporting_keeps_sources_separate_without_global_chronology() -> None:
    first = _trace("17:38:32.0|EXECUTION_STARTED\n", "first")
    second = _trace("17:38:31.0|EXECUTION_STARTED\n", "second")

    report = build_report([first, second])

    assert [item.source.source_id for item in report.timeline.sources] == [
        "first",
        "second",
    ]
    assert len(report.timeline.sources) == 2


def test_markdown_preserves_source_finding_and_timeline_order() -> None:
    report = build_report(
        (
            _trace(
                "17:38:32.0|EXCEPTION_THROWN|first exception\n"
                "17:38:31.0|FATAL_ERROR|first fatal\n",
                "first",
            ),
            _trace(
                "17:38:30.0|EXCEPTION_THROWN|second exception\n",
                "second",
            ),
        )
    )

    markdown = report_to_markdown(report)

    assert markdown.index("- source_id: first") < markdown.index(
        "- source_id: second"
    )

    finding_markers = [
        f"source: {finding.evidence.source_id} lines "
        f"{finding.evidence.source_line_start}-{finding.evidence.source_line_end}"
        for finding in report.findings
    ]
    assert [markdown.index(marker) for marker in finding_markers] == sorted(
        markdown.index(marker) for marker in finding_markers
    )

    first_source_start = markdown.index("### Source first")
    second_source_start = markdown.index("### Source second")
    first_timeline = markdown[first_source_start:second_source_start]
    assert first_timeline.index("lines 1-1") < first_timeline.index("lines 2-2")
    assert first_source_start < second_source_start


def test_report_counts_parser_diagnostics_and_domain_validation_issues() -> None:
    trace = _trace(
        "17:38:31.0|CUSTOM_EVENT|opaque\n"
        "17:38:31.1|METHOD_ENTRY\n",
        "diagnostic-coverage",
    )

    report = build_report((trace,))

    assert len(trace.diagnostics) == 1
    assert len(trace.issues) == 1
    assert report.parser_diagnostic_count == 1
    assert report.domain_validation_issue_count == 1


def test_json_indent_errors_propagate_from_standard_library() -> None:
    report = build_report([])

    with pytest.raises(TypeError, match="non-int"):
        report_to_json(report, indent=1.5)  # type: ignore[arg-type]
