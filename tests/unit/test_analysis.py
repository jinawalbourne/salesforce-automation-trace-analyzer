import io

import pytest

from salesforce_automation_trace_analyzer.analysis import (
    count_events,
    summarize_database_operations,
    summarize_execution_context,
    summarize_failures,
    summarize_limit_usage,
    summarize_timeline,
)
from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    ExecutionOutcome,
    RecordDisposition,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import parse_log


def _trace(content: str, source_id: str):
    log = ingest_log(io.BytesIO(content.encode()), filename=f"{source_id}.log")
    return interpret_trace(parse_log(log), source=SourceIdentity(source_id))


def test_count_events_includes_all_record_dispositions() -> None:
    trace = _trace(
        "header\n"
        "17:38:31.0|EXECUTION_STARTED\n"
        "17:38:31.1|CUSTOM_EVENT|data\n"
        "17:38:31.2|USER_DEBUG|message\n",
        "a",
    )

    result = count_events([trace])

    assert result.total_records == 4
    assert result.interpreted_events == 2
    assert result.counts_by_disposition[RecordDisposition.UNSTRUCTURED.value] == 1
    assert result.counts_by_disposition[RecordDisposition.UNKNOWN_EVENT.value] == 1
    assert result.counts_by_event_type["USER_DEBUG"] == 1


def test_count_events_distinguishes_complete_and_incomplete_event_objects() -> None:
    trace = _trace("17:38:31.0|METHOD_ENTRY\n", "incomplete")

    result = count_events([trace])

    assert result.interpreted_events == 1
    assert result.complete_events == 0
    assert result.incomplete_events == 1


def test_timeline_preserves_input_source_order_and_physical_record_order() -> None:
    first = _trace("17:38:31.0|EXECUTION_STARTED\n", "first")
    second = _trace("17:38:30.0|EXECUTION_STARTED\n", "second")

    result = summarize_timeline([first, second])

    assert [item.source.source_id for item in result.sources] == ["first", "second"]
    assert [item.evidence.source_line_start for item in result.sources[0].entries] == [1]


@pytest.mark.parametrize(
    "operation",
    [
        count_events,
        summarize_timeline,
        summarize_failures,
        summarize_database_operations,
        summarize_limit_usage,
        summarize_execution_context,
    ],
)
def test_duplicate_source_ids_are_rejected_by_all_analysis_operations(operation) -> None:
    first = _trace("17:38:31.0|EXECUTION_STARTED\n", "same")
    second = _trace("17:38:32.0|EXECUTION_FINISHED\n", "same")

    with pytest.raises(ValueError, match="Duplicate source ID"):
        operation([first, second])


def test_failure_summary_distinguishes_exception_from_explicit_failures() -> None:
    trace = _trace(
        "17:38:31.0|EXCEPTION_THROWN|Type: observed exception\n"
        "17:38:31.1|FATAL_ERROR|Type: fatal failure\n"
        "17:38:31.2|FLOW_ELEMENT_FAULT|id|Screen|failed element\n",
        "failures",
    )

    result = summarize_failures([trace])

    assert [item.outcome for item in result.observations] == [
        ExecutionOutcome.UNKNOWN,
        ExecutionOutcome.FAILED,
        ExecutionOutcome.FAILED,
    ]


def test_database_and_limit_summaries_use_only_explicit_fields() -> None:
    trace = _trace(
        "17:38:31.0|SOQL_EXECUTE_END|[1]|Rows:2|Duration:4\n"
        "17:38:31.1|DML_BEGIN|[2]|Op:Update|Type:Account|Rows:1\n"
        "17:38:31.2|LIMIT_USAGE_FOR_NS|(default)|Number of SOQL queries: 2 out of 100\n",
        "operations",
    )

    database = summarize_database_operations([trace])
    limits = summarize_limit_usage([trace])

    assert database.observations[0].rows == 2
    assert database.observations[0].explicit_duration == 4
    assert database.observations[1].operation == "Update"
    assert limits.observations[0].metrics[0].used == 2
    assert limits.observations[0].metrics[0].limit == 100


def test_database_and_timeline_summaries_preserve_structured_details() -> None:
    trace = _trace(
        "17:38:31.0|SOQL_EXECUTE_BEGIN|[1]|Aggregations:2|SELECT Id FROM Account\n"
        "17:38:31.1|SOQL_EXECUTE_END|[1]|Rows:3|Duration:4\n",
        "details",
    )

    database = summarize_database_operations([trace])
    timeline = summarize_timeline([trace])

    assert database.observations[0].query == "SELECT Id FROM Account"
    assert database.observations[0].aggregations == 2
    assert timeline.sources[0].entries[0].details is trace.events[0].details


def test_database_summary_preserves_query_with_embedded_pipe() -> None:
    trace = _trace(
        "17:38:31.0|SOQL_EXECUTE_BEGIN|[1]|Aggregations:0|SELECT Id FROM Account WHERE Name = 'A|B'\n",
        "query-pipe",
    )

    assert summarize_database_operations([trace]).observations[0].query == (
        "SELECT Id FROM Account WHERE Name = 'A|B'"
    )


def test_execution_context_summary_retains_observed_context_only() -> None:
    trace = _trace(
        "17:38:31.0|USER_INFO|[EXTERNAL]|005|user@example.invalid|(GMT-08:00) PST\n",
        "context",
    )

    result = summarize_execution_context([trace])

    assert result.observations[0].details.user_id == "005"
    assert result.observations[0].details.username == "user@example.invalid"
