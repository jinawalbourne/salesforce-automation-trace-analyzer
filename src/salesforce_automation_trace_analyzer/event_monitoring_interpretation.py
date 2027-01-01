"""Interpret parsed Event Monitoring records as typed events.

A shared core handles records and columns for any event type described by an
``_EventDefinition``. The caller chooses the type: :func:`interpret_event_log`
reads ApexExecution and :func:`interpret_queued_execution_log` reads
QueuedExecution. The type is never detected from the data.

Every parsed record yields one entry, in source order. Values are converted
only by the rules here; nothing is correlated or inferred. Each rule checks an
explicit pattern first because the standard-library parsers accept more forms
than are wanted. Messages never contain source values.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from .event_monitoring_schemas import (
    APEX_EXECUTION_COLUMNS,
    APEX_EXECUTION_EVENT_TYPE,
    APEX_EXECUTION_QUIDDITY_MEANINGS,
    QUEUED_EXECUTION_COLUMNS,
    QUEUED_EXECUTION_EVENT_TYPE,
    SalesforceFieldType,
)
from .models.event_monitoring import (
    ApexExecutionEvent,
    EventRecord,
    EventRecordDisposition,
    InterpretationIssue,
    InterpretationIssueCode,
    InterpretedEvent,
    InterpretedEventLog,
    QueuedExecutionEvent,
    Quiddity,
)
from .models.event_monitoring_csv import CsvEvidence, CsvRecord, ParsedCsv
from .models.results import FindingSeverity

_ID = re.compile(r"[A-Za-z0-9]{15}|[A-Za-z0-9]{18}")
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_DATETIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"T(?:[01][0-9]|2[0-3]):[0-9]{2}:[0-9]{2}\.[0-9]{3}Z"
)


@dataclass(frozen=True, slots=True)
class _EventDefinition:
    """What the shared core needs to know about one event type.

    ``build_event`` receives the converted values keyed by lower-case column
    name. It may replace values in that mapping before building the event, and
    may append issues of its own.
    """

    event_type: str
    columns: tuple[tuple[str, SalesforceFieldType], ...]
    disposition: EventRecordDisposition
    build_event: Callable[
        [CsvEvidence, dict[str, object], list[InterpretationIssue]],
        InterpretedEvent,
    ]


def interpret_event_log(parsed: ParsedCsv) -> InterpretedEventLog:
    """Interpret a parsed CSV source as ApexExecution without changing it.

    A record is an ApexExecution event only if its width matches the header and
    its ``EVENT_TYPE`` is exactly ``ApexExecution``. Columns are matched by
    exact header name; a manifest is not required. Nothing in the data raises:
    problems are reported as issues.
    """

    return _interpret(parsed, _APEX_EXECUTION)


def interpret_queued_execution_log(parsed: ParsedCsv) -> InterpretedEventLog:
    """Interpret a parsed CSV source as QueuedExecution without changing it.

    A record is a QueuedExecution event only if its width matches the header and
    its ``EVENT_TYPE`` is exactly ``QueuedExecution``. Columns are matched by
    exact header name; a manifest is not required. Nothing in the data raises:
    problems are reported as issues.

    No job kind or outcome is derived, and times are not converted to a unit.
    """

    return _interpret(parsed, _QUEUED_EXECUTION)


def _interpret(
    parsed: ParsedCsv, definition: _EventDefinition
) -> InterpretedEventLog:
    positions = {name: position for position, name in enumerate(parsed.header)}
    known = {name for name, _ in definition.columns}
    additional_columns = tuple(name for name in parsed.header if name not in known)

    issues = [
        _issue(
            FindingSeverity.WARNING,
            InterpretationIssueCode.MISSING_COLUMN,
            f"{definition.event_type} column {name} is not in the header.",
            parsed.header_evidence,
            name,
        )
        for name, _ in definition.columns
        if name not in positions
    ]
    issues.extend(
        _issue(
            FindingSeverity.INFO,
            InterpretationIssueCode.ADDITIONAL_COLUMN,
            f"Header column {positions[name] + 1} is not a known "
            f"{definition.event_type} column; its values are kept uninterpreted.",
            parsed.header_evidence,
            name,
        )
        for name in additional_columns
    )

    records = tuple(
        _interpret_record(record, definition, positions, len(parsed.header), issues)
        for record in parsed.records
    )

    return InterpretedEventLog(
        source_id=parsed.source_id,
        filename=parsed.source.filename,
        target_event_type=definition.event_type,
        header=parsed.header,
        header_evidence=parsed.header_evidence,
        records=records,
        additional_columns=additional_columns,
        parser_diagnostics=parsed.diagnostics,
        issues=tuple(issues),
    )


def _interpret_record(
    record: CsvRecord,
    definition: _EventDefinition,
    positions: dict[str, int],
    width: int,
    issues: list[InterpretationIssue],
) -> EventRecord:
    evidence = record.evidence

    # The parser's width diagnostic covers this; positions cannot be trusted.
    if len(record.fields) != width:
        return EventRecord(
            evidence, EventRecordDisposition.WIDTH_MISMATCH, record.fields
        )

    def raw(name: str) -> str:
        position = positions.get(name)
        return "" if position is None else record.fields[position]

    event_type = raw("EVENT_TYPE")
    if not event_type:
        return EventRecord(
            evidence, EventRecordDisposition.MISSING_EVENT_TYPE, record.fields
        )
    if event_type != definition.event_type:
        issues.append(
            _issue(
                FindingSeverity.INFO,
                InterpretationIssueCode.UNRECOGNIZED_EVENT_TYPE,
                f"EVENT_TYPE is not {definition.event_type}; the record was "
                "not interpreted.",
                evidence,
                "EVENT_TYPE",
            )
        )
        return EventRecord(
            evidence, EventRecordDisposition.OTHER_EVENT_TYPE, record.fields
        )

    values: dict[str, object] = {}
    invalid_columns: list[str] = []
    for name, field_type in definition.columns:
        text = raw(name)
        value = None
        if text:
            convert, requirement = _CONVERSIONS[field_type]
            value = convert(text)
            if value is None:
                invalid_columns.append(name)
                issues.append(
                    _issue(
                        FindingSeverity.WARNING,
                        InterpretationIssueCode.INVALID_VALUE,
                        f"Value of {name} is not {requirement}.",
                        evidence,
                        name,
                    )
                )
        values[name.lower()] = value

    event = definition.build_event(evidence, values, issues)
    return EventRecord(
        evidence,
        definition.disposition,
        record.fields,
        invalid_columns=tuple(invalid_columns),
        event=event,
    )


def _build_apex_execution_event(
    evidence: CsvEvidence,
    values: dict[str, object],
    issues: list[InterpretationIssue],
) -> ApexExecutionEvent:
    code = values["quiddity"]
    if code is not None:
        meaning = APEX_EXECUTION_QUIDDITY_MEANINGS.get(code)
        values["quiddity"] = Quiddity(code, meaning)
        if meaning is None:
            issues.append(
                _issue(
                    FindingSeverity.INFO,
                    InterpretationIssueCode.UNDOCUMENTED_QUIDDITY,
                    "QUIDDITY holds an undocumented code; it is kept without a "
                    "meaning.",
                    evidence,
                    "QUIDDITY",
                )
            )

    return ApexExecutionEvent(evidence=evidence, **values)


_APEX_EXECUTION = _EventDefinition(
    event_type=APEX_EXECUTION_EVENT_TYPE,
    columns=APEX_EXECUTION_COLUMNS,
    disposition=EventRecordDisposition.APEX_EXECUTION,
    build_event=_build_apex_execution_event,
)


def _build_queued_execution_event(
    evidence: CsvEvidence,
    values: dict[str, object],
    issues: list[InterpretationIssue],
) -> QueuedExecutionEvent:
    # No column needs more than its type conversion.
    return QueuedExecutionEvent(evidence=evidence, **values)


_QUEUED_EXECUTION = _EventDefinition(
    event_type=QUEUED_EXECUTION_EVENT_TYPE,
    columns=QUEUED_EXECUTION_COLUMNS,
    disposition=EventRecordDisposition.QUEUED_EXECUTION,
    build_event=_build_queued_execution_event,
)


def _issue(
    severity: FindingSeverity,
    code: InterpretationIssueCode,
    message: str,
    evidence: CsvEvidence,
    column_name: str,
) -> InterpretationIssue:
    return InterpretationIssue(
        severity=severity,
        code=code,
        message=message,
        source_id=evidence.source_id,
        evidence=evidence,
        column_name=column_name,
    )


# Each converter returns ``None`` for text that does not satisfy its rule.


def _to_string(text: str) -> str:
    return text


def _to_id(text: str) -> str | None:
    return text if _ID.fullmatch(text) else None


def _to_number(text: str) -> Decimal | None:
    if not _NUMBER.fullmatch(text):
        return None
    try:
        number = Decimal(text)
    except ArithmeticError:
        return None
    return number if number.is_finite() else None


def _to_boolean(text: str) -> bool | None:
    # "0" is the only representation seen in an export; no true literal is known.
    return False if text == "0" else None


def _to_datetime(text: str) -> datetime | None:
    if not _DATETIME.fullmatch(text):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


_CONVERSIONS: dict[SalesforceFieldType, tuple[Callable[[str], object], str]] = {
    SalesforceFieldType.STRING: (_to_string, "a string"),
    SalesforceFieldType.ID: (_to_id, "15 or 18 ASCII letters or digits"),
    SalesforceFieldType.NUMBER: (
        _to_number,
        "a representable number of the form [+|-]digits[.digits][(e|E)[+|-]digits] "
        "using ASCII digits",
    ),
    SalesforceFieldType.BOOLEAN: (_to_boolean, 'the verified Boolean literal "0"'),
    SalesforceFieldType.DATETIME: (
        _to_datetime,
        "a UTC date-time of the form YYYY-MM-DDTHH:MM:SS.sssZ",
    ),
}
