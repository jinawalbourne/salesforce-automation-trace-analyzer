"""Deterministic, evidence-backed operations over interpreted traces."""

from __future__ import annotations

from collections.abc import Sequence

from .models import (
    DatabaseOperationDetails,
    DatabaseOperationObservation,
    DatabaseSummary,
    EventCountSummary,
    ExecutionContextDetails,
    ExecutionContextObservation,
    ExecutionContextSummary,
    ExecutionOutcome,
    ExceptionDetails,
    FailureObservation,
    FailureSummary,
    FlowDetails,
    InterpretedTrace,
    LimitUsageDetails,
    LimitUsageObservation,
    LimitUsageSummary,
    RecordDisposition,
    SourceTimeline,
    TimelineEntry,
    TimelineSummary,
    immutable_counts,
)


def _validate_sources(traces: Sequence[InterpretedTrace]) -> None:
    ids: set[str] = set()
    for trace in traces:
        if trace.source.source_id in ids:
            raise ValueError(f"Duplicate source ID: {trace.source.source_id!r}")
        ids.add(trace.source.source_id)


def count_events(traces: Sequence[InterpretedTrace]) -> EventCountSummary:
    """Count evidence in caller-supplied source and record order."""

    _validate_sources(traces)
    disposition: dict[str, int] = {}
    event_types: dict[str, int] = {}
    categories: dict[str, int] = {}
    total = interpreted = complete = incomplete = 0
    for trace in traces:
        for record in trace.records:
            total += 1
            disposition[record.disposition.value] = disposition.get(record.disposition.value, 0) + 1
            if record.event is not None:
                interpreted += 1
                if record.disposition is RecordDisposition.INCOMPLETE_EVENT:
                    incomplete += 1
                else:
                    complete += 1
                event_types[record.event.event_type] = event_types.get(record.event.event_type, 0) + 1
                key = record.event.category.value
                categories[key] = categories.get(key, 0) + 1
    return EventCountSummary(
        total,
        interpreted,
        complete,
        incomplete,
        immutable_counts(disposition),
        immutable_counts(event_types),
        immutable_counts(categories),
    )


def summarize_timeline(traces: Sequence[InterpretedTrace]) -> TimelineSummary:
    """Return each source's record order; never merge or timestamp-sort sources."""

    _validate_sources(traces)
    sources = []
    for trace in traces:
        entries = tuple(
            TimelineEntry(
                record.evidence,
                record.disposition.value,
                record.event.event_type if record.event else None,
                record.event.timestamp if record.event else None,
                record.event.details if record.event else None,
            )
            for record in trace.records
        )
        sources.append(SourceTimeline(trace.source, entries))
    return TimelineSummary(tuple(sources))


def summarize_failures(traces: Sequence[InterpretedTrace]) -> FailureSummary:
    _validate_sources(traces)
    observations = []
    for trace in traces:
        for record in trace.records:
            event = record.event
            if event is None or event.event_type not in {
                "EXCEPTION_THROWN", "FATAL_ERROR", "FLOW_ELEMENT_ERROR", "FLOW_ELEMENT_FAULT"
            }:
                continue
            details = event.details
            message = details.message if isinstance(details, (ExceptionDetails, FlowDetails)) else None
            outcome = ExecutionOutcome.FAILED if event.event_type in {"FATAL_ERROR", "FLOW_ELEMENT_ERROR", "FLOW_ELEMENT_FAULT"} else ExecutionOutcome.UNKNOWN
            observations.append(FailureObservation(record.evidence, event.event_type, outcome, message))
    return FailureSummary(tuple(observations))


def summarize_database_operations(traces: Sequence[InterpretedTrace]) -> DatabaseSummary:
    _validate_sources(traces)
    observations = []
    for trace in traces:
        for record in trace.records:
            event = record.event
            if event is None or not isinstance(event.details, DatabaseOperationDetails):
                continue
            details = event.details
            observations.append(
                DatabaseOperationObservation(
                    record.evidence,
                    event.event_type,
                    details.operation,
                    details.object_type,
                    details.rows,
                    details.explicit_duration,
                    details.query,
                    details.aggregations,
                )
            )
    return DatabaseSummary(tuple(observations))


def summarize_limit_usage(traces: Sequence[InterpretedTrace]) -> LimitUsageSummary:
    """Report every inline metric and measurement line, in record order.

    An event with no metrics creates no observation. Repeated observations are
    never summed, merged, or deduplicated.
    """

    _validate_sources(traces)
    observations = []
    for trace in traces:
        for record in trace.records:
            event = record.event
            measurement = record.measurement
            if measurement is not None:
                observations.append(
                    LimitUsageObservation(
                        measurement.evidence,
                        "LIMIT_USAGE_FOR_NS",
                        (measurement.metric,),
                        measurement.namespace,
                        measurement.header_evidence,
                    )
                )
            elif (
                event is not None
                and isinstance(event.details, LimitUsageDetails)
                and event.details.metrics
            ):
                observations.append(
                    LimitUsageObservation(
                        record.evidence,
                        event.event_type,
                        event.details.metrics,
                        event.details.namespace,
                    )
                )
    return LimitUsageSummary(tuple(observations))


def summarize_execution_context(traces: Sequence[InterpretedTrace]) -> ExecutionContextSummary:
    _validate_sources(traces)
    observations = []
    for trace in traces:
        for record in trace.records:
            event = record.event
            if event is not None and isinstance(event.details, ExecutionContextDetails):
                observations.append(ExecutionContextObservation(record.evidence, event.details))
    return ExecutionContextSummary(tuple(observations))
