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
    FindingSeverity,
    FlowDetails,
    InterpretedTrace,
    LimitMeasurement,
    LimitMetric,
    LimitUsageDetails,
    PlatformEventDetails,
    RecordDisposition,
    RecordInterpretation,
    SourceIdentity,
    EvidenceRef,
)
from .parsing import (
    MAX_NUMERIC_DIGITS,
    ParseDiagnostic,
    ParsedTrace,
    RecordClassification,
    TraceRecord,
)

_LIMIT_HEADER_EVENT = "LIMIT_USAGE_FOR_NS"
_LIMIT_MARKER_EVENTS = {"CUMULATIVE_LIMIT_USAGE", "CUMULATIVE_LIMIT_USAGE_END"}

# The first colon followed by "used out of limit" ends a measurement's label.
_MEASUREMENT_BOUNDARY_RE = re.compile(r": ?(?P<used>[0-9]+) out of (?P<limit>[0-9]+)")
_RECOGNIZED_SUFFIX = "******* CLOSE TO LIMIT"

# Inline metrics: name ":" used [ "out of" limit [ suffix ] ] (ADR 0012).
_OUT_OF_RE = re.compile(r"(?:\A|[ \t]+)out of(?:[ \t]+|\Z)")
_ASCII_NUMBER_RE = re.compile(r"[0-9]+")
# Limit-like text in a part that has no ":" and so is not read.
_UNREAD_LIMIT_RE = re.compile(r"\d[ \t]+out of[ \t]+\d")
# Inline limit issues, in the order they are reported.
_LIMIT_ISSUES = {
    "LIMIT_VALUE_TOO_LARGE": (
        FindingSeverity.WARNING,
        "A limit value has too many digits to be read and is reported as unknown.",
    ),
    "NON_ASCII_LIMIT_VALUE": (
        FindingSeverity.WARNING,
        "A limit value uses non-ASCII digits and is reported as unknown.",
    ),
    "MALFORMED_LIMIT_VALUE": (
        FindingSeverity.WARNING,
        "A limit metric has no name, no value, or a value that is not a plain "
        "number.",
    ),
    "UNRECOGNIZED_LIMIT_SUFFIX": (
        FindingSeverity.INFO,
        "A limit metric is followed by unfamiliar text, which is not read.",
    ),
    "UNREAD_LIMIT_TEXT": (
        FindingSeverity.INFO,
        "Text that looks like limit usage has no metric name before a colon and "
        "is not read.",
    ),
}


def interpret_trace(
    parsed: ParsedTrace, *, source: SourceIdentity
) -> InterpretedTrace:
    """Interpret every parser record exactly once, preserving source order.

    Domain models contain references to source locations, not raw source text.
    Callers must retain ``parsed`` (or an equivalent source registry) to resolve
    those references later.
    """

    records = _interpret_records(parsed.records, source.source_id)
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


def _interpret_records(
    records: tuple[TraceRecord, ...], source_id: str
) -> tuple[RecordInterpretation, ...]:
    """Interpret records in order, associating limit measurements (ADR 0010).

    The only state carried between records is the active block's namespace and
    header location. A valid ``LIMIT_USAGE_FOR_NS`` header opens a block, and
    only the measurement lines immediately after it belong to it. Any other
    record closes it.
    """

    interpreted: list[RecordInterpretation] = []
    block: tuple[str, EvidenceRef] | None = None
    for record in records:
        if block is not None and record.classification is RecordClassification.UNSTRUCTURED:
            entry = _interpret_block_line(record, source_id, *block)
            if entry.measurement is None:
                block = None
        else:
            entry = _interpret_record(record, source_id)
            block = _opened_block(entry)
        interpreted.append(entry)
    return tuple(interpreted)


def _opened_block(entry: RecordInterpretation) -> tuple[str, EvidenceRef] | None:
    event = entry.event
    if event is None or not isinstance(event.details, LimitUsageDetails):
        return None
    if event.details.namespace is None:
        return None
    return event.details.namespace, entry.evidence


def _interpret_block_line(
    record: TraceRecord,
    source_id: str,
    namespace: str,
    header_evidence: EvidenceRef,
) -> RecordInterpretation:
    """Interpret an unstructured line that directly follows a block line."""

    evidence = EvidenceRef(source_id, record.source_line_start, record.source_line_end)
    # Split as the parser did, so that no line terminator counts as content.
    line = next(iter(record.raw_text.splitlines()), "")
    parsed = _parse_measurement(line)
    if parsed is None:
        issues: tuple[DomainValidationIssue, ...] = ()
        if line.startswith((" ", "\t")) and line.strip():
            issues = (
                DomainValidationIssue(
                    evidence,
                    "UNRECOGNIZED_LIMIT_LINE",
                    "An indented line in a limit-usage block is not a recognized "
                    "measurement, so the block ends here.",
                ),
            )
        return RecordInterpretation(
            evidence, RecordDisposition.UNSTRUCTURED, issues=issues
        )

    metric, has_unfamiliar_suffix = parsed
    issues = ()
    if has_unfamiliar_suffix:
        issues = (
            DomainValidationIssue(
                evidence,
                "UNRECOGNIZED_LIMIT_SUFFIX",
                "A limit measurement has an unfamiliar suffix; its values were read.",
                FindingSeverity.INFO,
            ),
        )
    return RecordInterpretation(
        evidence,
        RecordDisposition.LIMIT_MEASUREMENT,
        issues=issues,
        measurement=LimitMeasurement(evidence, metric, namespace, header_evidence),
    )


def _parse_measurement(line: str) -> tuple[LimitMetric, bool] | None:
    """Read ``indent label: used out of limit [suffix]``, or return ``None``.

    The flag is true when the line carries an unfamiliar suffix.
    """

    body = line.lstrip(" \t")
    if body == line:
        return None
    boundary = _MEASUREMENT_BOUNDARY_RE.search(body)
    if boundary is None or boundary.start() == 0:
        return None
    used, limit = boundary["used"], boundary["limit"]
    if max(len(used), len(limit)) > MAX_NUMERIC_DIGITS:
        return None
    remainder = body[boundary.end():]
    suffix = remainder.strip(" \t")
    if suffix and (remainder[0] not in " \t" or suffix[0] in "0123456789"):
        return None
    metric = LimitMetric(body[: boundary.start()], int(used), int(limit))
    return metric, bool(suffix) and suffix != _RECOGNIZED_SUFFIX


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
    # An informational issue does not make an event incomplete (ADR 0012).
    disposition = (
        RecordDisposition.INCOMPLETE_EVENT
        if any(issue.severity is not FindingSeverity.INFO for issue in issues)
        else RecordDisposition.INTERPRETED_EVENT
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
    "TESTING_LIMITS",
} | _LIMIT_MARKER_EVENTS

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

    if (
        event_type == _LIMIT_HEADER_EVENT
        and record.payload is not None
        and _limit_namespace(record) is None
    ):
        issues.append(
            DomainValidationIssue(
                evidence,
                "INVALID_LIMIT_NAMESPACE",
                "LIMIT_USAGE_FOR_NS has no valid namespace, so no measurement "
                "lines are associated with it.",
            )
        )

    problems = _inline_limit_problems(record)
    issues.extend(
        DomainValidationIssue(evidence, code, message, severity)
        for code, (severity, message) in _LIMIT_ISSUES.items()
        if code in problems
    )
    return tuple(issues)


def _limit_namespace(record: TraceRecord) -> str | None:
    """Return a header's namespace verbatim, or ``None`` if missing or invalid.

    A first payload part containing ":" is an inline metric, not a namespace.
    """

    if record.event_type != _LIMIT_HEADER_EVENT or record.payload is None:
        return None
    first = record.payload.split("|", 1)[0]
    if not first.strip() or ":" in first:
        return None
    return first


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
        if record.event_type in _LIMIT_MARKER_EVENTS:
            return None
        parsed = (_parse_inline_metric(part)[0] for part in parts if ":" in part)
        return LimitUsageDetails(
            tuple(metric for metric in parsed if metric is not None),
            _limit_namespace(record),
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


def _parse_inline_metric(part: str) -> tuple[LimitMetric | None, set[str]]:
    """Read one ``name: used [out of limit [suffix]]`` part (ADR 0012).

    Return the metric, or ``None`` when it has no name, with the codes of the
    issues found. An unreadable value is ``None`` in its own position.
    """

    name, _, remainder = part.partition(":")
    name = name.strip()
    if not name:
        return None, {"MALFORMED_LIMIT_VALUE"}

    text = remainder.strip(" \t")
    problems: set[str] = set()
    separator = _OUT_OF_RE.search(text)
    if separator is None:
        used, problem = _limit_value(text)
        limit = None
    else:
        used, problem = _limit_value(text[: separator.start()])
        right = text[separator.end():]
        limit_text, suffix = (re.split(r"[ \t]+", right, maxsplit=1) + [""])[:2]
        if suffix[:1].isdigit():
            # "100 000" is one malformed limit, not a limit and a suffix.
            limit_text, suffix = right, ""
        limit, limit_problem = _limit_value(limit_text)
        if limit_problem is not None:
            problems.add(limit_problem)
        if suffix and suffix != _RECOGNIZED_SUFFIX:
            problems.add("UNRECOGNIZED_LIMIT_SUFFIX")
    if problem is not None:
        problems.add(problem)
    return LimitMetric(name, used, limit), problems


def _limit_value(text: str) -> tuple[int | None, str | None]:
    """Convert one value, or return the issue code saying why it was not."""

    if any(char.isdecimal() and not char.isascii() for char in text):
        return None, "NON_ASCII_LIMIT_VALUE"
    if not _ASCII_NUMBER_RE.fullmatch(text):
        return None, "MALFORMED_LIMIT_VALUE"
    if len(text) > MAX_NUMERIC_DIGITS:
        return None, "LIMIT_VALUE_TOO_LARGE"
    return int(text), None


def _namespace_slot_problems(part: str) -> set[str]:
    """Return the numeric safety issues of an invalid namespace slot.

    The slot is already reported as ``INVALID_LIMIT_NAMESPACE``, so no grammar
    issue is added. It is checked even when it has no metric name.
    """

    _, separator, remainder = part.partition(":")
    if not separator:
        return set()
    problems = _parse_inline_metric(f"slot:{remainder}")[1]
    return problems & {"LIMIT_VALUE_TOO_LARGE", "NON_ASCII_LIMIT_VALUE"}


def _inline_limit_problems(record: TraceRecord) -> set[str]:
    if (
        record.category is None
        or record.category.value != "governor_limit"
        or record.event_type in _LIMIT_MARKER_EVENTS
    ):
        return set()
    parts = _parts(record)
    problems: set[str] = set()
    if record.event_type == _LIMIT_HEADER_EVENT and parts:
        if _limit_namespace(record) is None:
            problems |= _namespace_slot_problems(parts[0])
        parts = parts[1:]
    for part in parts:
        if ":" in part:
            problems |= _parse_inline_metric(part)[1]
        elif _UNREAD_LIMIT_RE.search(part):
            problems.add("UNREAD_LIMIT_TEXT")
    return problems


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
