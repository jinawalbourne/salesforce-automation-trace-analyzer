"""Interpret parsed Event Monitoring records as ApexExecution events.

Every parsed record yields one entry, in source order. Values are converted
only by the rules here; nothing is correlated or inferred. Each rule checks an
explicit pattern first because the standard-library parsers accept more forms
than are wanted. Messages never contain source values.
"""

import re
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from .event_monitoring_schemas import (
    APEX_EXECUTION_COLUMNS,
    APEX_EXECUTION_EVENT_TYPE,
    APEX_EXECUTION_QUIDDITY_MEANINGS,
    SalesforceFieldType,
)
from .models.event_monitoring import (
    ApexExecutionEvent,
    EventRecord,
    EventRecordDisposition,
    InterpretationIssue,
    InterpretationIssueCode,
    InterpretedEventLog,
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


def interpret_event_log(parsed: ParsedCsv) -> InterpretedEventLog:
    """Interpret a parsed CSV source without changing it.

    A record is an ApexExecution event only if its width matches the header and
    its ``EVENT_TYPE`` is exactly ``ApexExecution``. Columns are matched by
    exact header name; a manifest is not required. Nothing in the data raises:
    problems are reported as issues.
    """

    positions = {name: position for position, name in enumerate(parsed.header)}
    known = {name for name, _ in APEX_EXECUTION_COLUMNS}
    additional_columns = tuple(name for name in parsed.header if name not in known)

    issues = [
        _issue(
            FindingSeverity.WARNING,
            InterpretationIssueCode.MISSING_COLUMN,
            f"ApexExecution column {name} is not in the header.",
            parsed.header_evidence,
            name,
        )
        for name, _ in APEX_EXECUTION_COLUMNS
        if name not in positions
    ]
    issues.extend(
        _issue(
            FindingSeverity.INFO,
            InterpretationIssueCode.ADDITIONAL_COLUMN,
            f"Header column {positions[name] + 1} is not a known ApexExecution "
            "column; its values are kept uninterpreted.",
            parsed.header_evidence,
            name,
        )
        for name in additional_columns
    )

    records = tuple(
        _interpret_record(record, positions, len(parsed.header), issues)
        for record in parsed.records
    )

    return InterpretedEventLog(
        source_id=parsed.source_id,
        filename=parsed.source.filename,
        header=parsed.header,
        header_evidence=parsed.header_evidence,
        records=records,
        additional_columns=additional_columns,
        parser_diagnostics=parsed.diagnostics,
        issues=tuple(issues),
    )


def _interpret_record(
    record: CsvRecord,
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
    if event_type != APEX_EXECUTION_EVENT_TYPE:
        issues.append(
            _issue(
                FindingSeverity.INFO,
                InterpretationIssueCode.UNRECOGNIZED_EVENT_TYPE,
                f"EVENT_TYPE is not {APEX_EXECUTION_EVENT_TYPE}; the record was "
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
    for name, field_type in APEX_EXECUTION_COLUMNS:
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

    return EventRecord(
        evidence,
        EventRecordDisposition.APEX_EXECUTION,
        record.fields,
        invalid_columns=tuple(invalid_columns),
        event=ApexExecutionEvent(evidence=evidence, **values),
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
