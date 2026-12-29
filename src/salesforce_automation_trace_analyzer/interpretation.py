"""Convert parser records into parser-independent domain evidence."""

from __future__ import annotations

import re

from .models import (
    ApexDetails,
    DatabaseOperationDetails,
    DiagnosticSeverity,
    DomainDiagnostic,
    DomainEvent,
    DomainTimestamp,
    DomainValidationIssue,
    EventCategory,
    ExceptionDetails,
    ExecutionContextDetails,
    FlowDetails,
    InterpretedTrace,
    LimitMetric,
    LimitUsageDetails,
    PlatformEventDetails,
    RecordDisposition,
    RecordInterpretation,
    SourceIdentity,
    EvidenceRef,
)
from .parsing import ParseDiagnostic, ParsedTrace, RecordClassification, TraceRecord


def interpret_trace(
    parsed: ParsedTrace, *, source: SourceIdentity
) -> InterpretedTrace:
    """Interpret every parser record exactly once, preserving source order.

    Domain models contain references to source locations, not raw source text.
    Callers must retain ``parsed`` (or an equivalent source registry) to resolve
    those references later.
    """

    records = tuple(
        _interpret_record(record, source.source_id) for record in parsed.records
    )
    diagnostics = tuple(
        _convert_diagnostic(diagnostic, source.source_id)
        for diagnostic in parsed.diagnostics
    )
    return InterpretedTrace(
        source=source, records=records, diagnostics=diagnostics
    )


def _convert_diagnostic(
    diagnostic: ParseDiagnostic, source_id: str
) -> DomainDiagnostic:
    return DomainDiagnostic(
        evidence=EvidenceRef(
            source_id, diagnostic.source_line_start, diagnostic.source_line_end
        ),
        severity=DiagnosticSeverity(diagnostic.severity.value),
        code=diagnostic.code,
        message=diagnostic.message,
    )


def _interpret_record(record: TraceRecord, source_id: str) -> RecordInterpretation:
    evidence = EvidenceRef(source_id, record.source_line_start, record.source_line_end)
    if record.classification is RecordClassification.UNSTRUCTURED:
        return RecordInterpretation(evidence, RecordDisposition.UNSTRUCTURED)
    if record.classification is RecordClassification.UNKNOWN_EVENT:
        return RecordInterpretation(evidence, RecordDisposition.UNKNOWN_EVENT)
    if record.classification is RecordClassification.MALFORMED:
        issue = DomainValidationIssue(
            evidence, "MALFORMED_PARSER_RECORD", "The parser marked this record malformed."
        )
        return RecordInterpretation(evidence, RecordDisposition.MALFORMED, issues=(issue,))

    assert record.event_type is not None
    assert record.category is not None
    event = DomainEvent(
        evidence=evidence,
        event_type=record.event_type,
        category=EventCategory(record.category.value),
        timestamp=_timestamp(record),
        details=_details(record),
    )
    issues = list(_record_issues(record, evidence))
    disposition = (
        RecordDisposition.INCOMPLETE_EVENT if issues else RecordDisposition.INTERPRETED_EVENT
    )
    return RecordInterpretation(evidence, disposition, event, tuple(issues))


_NO_PAYLOAD_EVENTS = {
    "EXECUTION_STARTED",
    "EXECUTION_FINISHED",
    "CODE_UNIT_FINISHED",
    "FLOW_START_INTERVIEW_END",
    "FLOW_ELEMENT_END",
    "DML_END",
    "SOQL_EXECUTE_END",
    "SOSL_EXECUTE_END",
    "QUERY_MORE_END",
    "EVENT_SERVICE_PUB_END",
    "EVENT_SERVICE_SUB_END",
}

_FLOW_REQUIRED_PARTS = {
    "FLOW_CREATE_INTERVIEW_BEGIN": 3,
    "FLOW_CREATE_INTERVIEW_END": 2,
    "FLOW_CREATE_INTERVIEW_ERROR": 4,
    "FLOW_START_INTERVIEW_BEGIN": 2,
    "FLOW_START_INTERVIEW_END": 2,
    "FLOW_ELEMENT_BEGIN": 3,
    "FLOW_ELEMENT_END": 3,
    "FLOW_ELEMENT_ERROR": 3,
    "FLOW_ELEMENT_FAULT": 3,
}


def _record_issues(
    record: TraceRecord, evidence: EvidenceRef
) -> tuple[DomainValidationIssue, ...]:
    event_type = record.event_type or ""
    issues: list[DomainValidationIssue] = []
    if record.payload is None and event_type not in _NO_PAYLOAD_EVENTS:
        issues.append(
            DomainValidationIssue(
                evidence, "MISSING_PAYLOAD", "The recognized event has no payload."
            )
        )

    required_parts = _FLOW_REQUIRED_PARTS.get(event_type)
    if required_parts is not None and record.payload is not None:
        parts = record.payload.split("|")
        if len(parts) < required_parts or any(
            not parts[index] for index in range(min(len(parts), required_parts))
        ):
            issues.append(
                DomainValidationIssue(
                    evidence,
                    "INCOMPLETE_FLOW_PAYLOAD",
                    f"{event_type} has fewer than {required_parts} complete payload fields.",
                )
            )
    return tuple(issues)


def _timestamp(record: TraceRecord) -> DomainTimestamp | None:
    if record.timestamp is None:
        return None
    return DomainTimestamp(
        raw_text=record.timestamp.raw_text,
        local_time=record.timestamp.local_time,
        elapsed_nanoseconds=record.timestamp.elapsed_nanoseconds,
    )


def _parts(record: TraceRecord) -> list[str]:
    return [] if record.payload is None else record.payload.split("|")


def _details(record: TraceRecord):
    parts = _parts(record)
    category = record.category
    if category is None:
        return None
    if category.value in {"code_unit", "method"}:
        return _apex_details(record.event_type or "", parts)
    if category.value == "flow":
        return _flow_details(record.event_type or "", parts)
    if category.value == "database":
        return _database_details(record.event_type or "", parts, record.payload)
    if category.value == "exception":
        return _exception_details(record)
    if category.value == "governor_limit":
        return LimitUsageDetails(
            tuple(_limit_metric(part) for part in parts if ":" in part)
        )
    if category.value == "context":
        return _context_details(record.event_type or "", parts)
    if category.value == "platform_event":
        return PlatformEventDetails(
            event_name=parts[0] if parts else None,
            operation="publish" if "_PUB_" in (record.event_type or "") else "subscribe",
        )
    return None


def _apex_details(event_type: str, parts: list[str]) -> ApexDetails:
    source_line = _integer_after_prefix(parts, "[")
    values = [part for part in parts if part and not part.startswith("[")]
    if event_type.startswith("CODE_UNIT"):
        return ApexDetails(
            code_unit=values[0] if values else None,
            type_ref=values[1] if len(values) > 1 else None,
            source_line=source_line,
        )
    if event_type.startswith("SYSTEM_CONSTRUCTOR"):
        return ApexDetails(
            method=values[0] if values else None,
            source_line=source_line,
        )
    if event_type.startswith("CONSTRUCTOR"):
        return ApexDetails(
            class_id=values[0] if values else None,
            method=values[1] if len(values) > 1 else None,
            type_ref=values[2] if len(values) > 2 else None,
            source_line=source_line,
        )
    return ApexDetails(
        class_id=values[0] if len(values) > 1 else None,
        method=values[-1] if values else None,
        type_ref=values[2] if len(values) > 2 else None,
        source_line=source_line,
    )


def _flow_details(event_type: str, parts: list[str]) -> FlowDetails:
    if event_type == "FLOW_CREATE_INTERVIEW_BEGIN":
        return FlowDetails(
            organization_id=_part(parts, 0),
            definition_id=_part(parts, 1),
            version_id=_part(parts, 2),
        )
    if event_type == "FLOW_CREATE_INTERVIEW_END":
        return FlowDetails(
            interview_id=_part(parts, 0),
            flow_name=_part(parts, 1),
        )
    if event_type == "FLOW_CREATE_INTERVIEW_ERROR":
        return FlowDetails(
            message=_part(parts, 0),
            organization_id=_part(parts, 1),
            definition_id=_part(parts, 2),
            version_id=_part(parts, 3),
        )
    if event_type in {"FLOW_START_INTERVIEW_BEGIN", "FLOW_START_INTERVIEW_END"}:
        return FlowDetails(
            interview_id=_part(parts, 0),
            flow_name=_part(parts, 1),
        )
    if event_type in {"FLOW_ELEMENT_BEGIN", "FLOW_ELEMENT_END"}:
        return FlowDetails(
            interview_id=_part(parts, 0),
            element_type=_part(parts, 1),
            element_name=_part(parts, 2),
        )
    if event_type in {"FLOW_ELEMENT_ERROR", "FLOW_ELEMENT_FAULT"}:
        return FlowDetails(
            message=_part(parts, 0),
            element_type=_part(parts, 1),
            element_name=_part(parts, 2),
        )

    values = [part for part in parts if part]
    return FlowDetails(
        interview_id=values[0] if values else None,
        flow_name=values[1] if len(values) > 1 and "INTERVIEW" in event_type else None,
        element_type=values[1] if len(values) > 1 and "ELEMENT" in event_type else None,
        element_name=values[2] if len(values) > 2 and "ELEMENT" in event_type else None,
        action_name=values[1] if len(values) > 1 and "ACTION" in event_type else None,
        message=values[-1] if "ERROR" in event_type or "FAULT" in event_type else None,
    )


def _database_details(
    event_type: str, parts: list[str], payload: str | None
) -> DatabaseOperationDetails:
    values = [part for part in parts if part]
    fields: dict[str, str] = {}
    for value in values:
        if ":" in value:
            key, _, item = value.partition(":")
            fields[key.strip().lower()] = item.strip()
    query = _database_query(event_type, payload)
    return DatabaseOperationDetails(
        operation=fields.get("op"),
        object_type=fields.get("type"),
        rows=_integer(fields.get("rows")),
        explicit_duration=_integer(fields.get("duration")),
        query=query,
        aggregations=_integer(fields.get("aggregations")),
    )


def _database_query(event_type: str, payload: str | None) -> str | None:
    if payload is None or event_type not in {"SOQL_EXECUTE_BEGIN", "SOSL_EXECUTE_BEGIN"}:
        return None

    remainder = payload
    first, separator, rest = remainder.partition("|")
    if first.startswith("[") and first.endswith("]") and separator:
        remainder = rest
    if remainder.lower().startswith("aggregations:"):
        _, separator, rest = remainder.partition("|")
        remainder = rest if separator else ""
    return remainder or None


def _exception_details(record: TraceRecord) -> ExceptionDetails:
    text = record.payload or ""
    exception_type, separator, message = text.partition(":")
    return ExceptionDetails(exception_type.strip() or None, message.strip() if separator else None)


def _context_details(event_type: str, parts: list[str]) -> ExecutionContextDetails:
    if event_type == "USER_INFO":
        values = [part for part in parts if part and part != "[EXTERNAL]"]
        return ExecutionContextDetails(
            user_id=values[0] if values else None,
            username=values[1] if len(values) > 1 else None,
            timezone=values[2] if len(values) > 2 else None,
        )
    return ExecutionContextDetails(
        log_level=parts[1] if len(parts) > 1 else None,
        message=parts[-1] if parts else None,
    )


def _limit_metric(value: str) -> LimitMetric:
    name, _, remainder = value.partition(":")
    numbers = [int(item) for item in re.findall(r"\d+", remainder)]
    return LimitMetric(name.strip(), numbers[0] if numbers else None, numbers[1] if len(numbers) > 1 else None)


def _integer_after_prefix(values: list[str], prefix: str) -> int | None:
    for value in values:
        if value.startswith(prefix) and value.endswith("]"):
            return _integer(value[1:-1])
    return None


def _part(values: list[str], index: int) -> str | None:
    if index >= len(values) or values[index] == "":
        return None
    return values[index]


def _integer(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None
