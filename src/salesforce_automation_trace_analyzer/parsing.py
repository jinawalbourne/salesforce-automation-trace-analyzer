"""Parse Salesforce debug-log lines without discarding source evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time
from enum import Enum

from .ingestion import IngestedLog


class RecordClassification(str, Enum):
    """Classification assigned to each physical source record."""

    RECOGNIZED = "RECOGNIZED"
    UNKNOWN_EVENT = "UNKNOWN_EVENT"
    MALFORMED = "MALFORMED"
    UNSTRUCTURED = "UNSTRUCTURED"


class DiagnosticSeverity(str, Enum):
    """Severity of a non-fatal parsing diagnostic."""

    INFO = "INFO"
    WARNING = "WARNING"


class EventCategory(str, Enum):
    """Broad category for an initially supported Salesforce event."""

    EXECUTION = "execution"
    CODE_UNIT = "code_unit"
    METHOD = "method"
    FLOW = "flow"
    DATABASE = "database"
    EXCEPTION = "exception"
    GOVERNOR_LIMIT = "governor_limit"
    CONTEXT = "context"
    PLATFORM_EVENT = "platform_event"


@dataclass(frozen=True, slots=True)
class TraceTimestamp:
    """A Salesforce timestamp with optional relative elapsed time."""

    raw_text: str
    local_time: time | None
    elapsed_nanoseconds: int | None


@dataclass(frozen=True, slots=True)
class ParseDiagnostic:
    """A non-fatal issue associated with one or more source lines."""

    severity: DiagnosticSeverity
    code: str
    message: str
    source_line_start: int
    source_line_end: int


@dataclass(frozen=True, slots=True)
class TraceRecord:
    """One physical source line and the information safely extracted from it."""

    source_line_start: int
    source_line_end: int
    raw_text: str
    classification: RecordClassification
    timestamp: TraceTimestamp | None
    event_type: str | None
    payload: str | None
    category: EventCategory | None


@dataclass(frozen=True, slots=True)
class ParsedTrace:
    """Lossless parser output for one ingested log."""

    source: IngestedLog
    records: tuple[TraceRecord, ...]
    diagnostics: tuple[ParseDiagnostic, ...]


# An elapsed time or limit value is converted to an integer only if it is at most
# this many ASCII digits (ADR 0011). Checked before int().
MAX_NUMERIC_DIGITS = 18

_EVENT_ENVELOPE_RE = re.compile(
    r"^(?P<timestamp>\d{2}:\d{2}:\d{2}\.\d+(?:\s+\(\d+\))?)\|(?P<body>.*)$"
)
_TIMESTAMP_SHAPE_RE = re.compile(
    r"^\d{2}:\d{2}:\d{2}\.\d+(?:\s+\(\d+\))?$"
)
_EVENT_IDENTIFIER_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

_EVENT_CATEGORIES: dict[str, EventCategory] = {
    "EXECUTION_STARTED": EventCategory.EXECUTION,
    "EXECUTION_FINISHED": EventCategory.EXECUTION,
    "CODE_UNIT_STARTED": EventCategory.CODE_UNIT,
    "CODE_UNIT_FINISHED": EventCategory.CODE_UNIT,
    "METHOD_ENTRY": EventCategory.METHOD,
    "METHOD_EXIT": EventCategory.METHOD,
    "CONSTRUCTOR_ENTRY": EventCategory.METHOD,
    "CONSTRUCTOR_EXIT": EventCategory.METHOD,
    "SYSTEM_METHOD_ENTRY": EventCategory.METHOD,
    "SYSTEM_METHOD_EXIT": EventCategory.METHOD,
    "SYSTEM_CONSTRUCTOR_ENTRY": EventCategory.METHOD,
    "SYSTEM_CONSTRUCTOR_EXIT": EventCategory.METHOD,
    "FLOW_CREATE_INTERVIEW_BEGIN": EventCategory.FLOW,
    "FLOW_CREATE_INTERVIEW_END": EventCategory.FLOW,
    "FLOW_CREATE_INTERVIEW_ERROR": EventCategory.FLOW,
    "FLOW_START_INTERVIEW_BEGIN": EventCategory.FLOW,
    "FLOW_START_INTERVIEW_END": EventCategory.FLOW,
    "FLOW_ELEMENT_BEGIN": EventCategory.FLOW,
    "FLOW_ELEMENT_END": EventCategory.FLOW,
    "FLOW_ELEMENT_ERROR": EventCategory.FLOW,
    "FLOW_ELEMENT_FAULT": EventCategory.FLOW,
    "FLOW_ACTIONCALL_DETAIL": EventCategory.FLOW,
    "FLOW_SUBFLOW_DETAIL": EventCategory.FLOW,
    "WF_FLOW_ACTION_BEGIN": EventCategory.FLOW,
    "WF_FLOW_ACTION_END": EventCategory.FLOW,
    "WF_FLOW_ACTION_ERROR": EventCategory.FLOW,
    "SOQL_EXECUTE_BEGIN": EventCategory.DATABASE,
    "SOQL_EXECUTE_END": EventCategory.DATABASE,
    "SOSL_EXECUTE_BEGIN": EventCategory.DATABASE,
    "SOSL_EXECUTE_END": EventCategory.DATABASE,
    "DML_BEGIN": EventCategory.DATABASE,
    "DML_END": EventCategory.DATABASE,
    "QUERY_MORE_BEGIN": EventCategory.DATABASE,
    "QUERY_MORE_END": EventCategory.DATABASE,
    "EXCEPTION_THROWN": EventCategory.EXCEPTION,
    "FATAL_ERROR": EventCategory.EXCEPTION,
    "LIMIT_USAGE_FOR_NS": EventCategory.GOVERNOR_LIMIT,
    "FLOW_ELEMENT_LIMIT_USAGE": EventCategory.GOVERNOR_LIMIT,
    "FLOW_START_INTERVIEW_LIMIT_USAGE": EventCategory.GOVERNOR_LIMIT,
    "FLOW_INTERVIEW_FINISHED_LIMIT_USAGE": EventCategory.GOVERNOR_LIMIT,
    "TESTING_LIMITS": EventCategory.GOVERNOR_LIMIT,
    "CUMULATIVE_LIMIT_USAGE": EventCategory.GOVERNOR_LIMIT,
    "CUMULATIVE_LIMIT_USAGE_END": EventCategory.GOVERNOR_LIMIT,
    "USER_INFO": EventCategory.CONTEXT,
    "USER_DEBUG": EventCategory.CONTEXT,
    "EVENT_SERVICE_PUB_BEGIN": EventCategory.PLATFORM_EVENT,
    "EVENT_SERVICE_PUB_END": EventCategory.PLATFORM_EVENT,
    "EVENT_SERVICE_SUB_BEGIN": EventCategory.PLATFORM_EVENT,
    "EVENT_SERVICE_SUB_END": EventCategory.PLATFORM_EVENT,
}


def parse_log(log: IngestedLog) -> ParsedTrace:
    """Parse an :class:`IngestedLog` while preserving every source character.

    Parsing is intentionally limited to line envelopes, timestamps, event
    identifiers, and broad event categories. Every physical line becomes one
    record, including blank, header-like, unknown, and malformed content.
    """

    records: list[TraceRecord] = []
    diagnostics: list[ParseDiagnostic] = []

    # Derive physical lines from content so the reconstruction invariant is
    # guaranteed even if a caller manually constructs an inconsistent
    # IngestedLog. The normal ingestion path already provides the same lines.
    source_lines = tuple(log.content.splitlines(keepends=True))
    for line_number, raw_text in enumerate(source_lines, start=1):
        record, line_diagnostics = _parse_line(raw_text, line_number)
        records.append(record)
        diagnostics.extend(line_diagnostics)

    return ParsedTrace(
        source=log,
        records=tuple(records),
        diagnostics=tuple(diagnostics),
    )


def _parse_line(
    raw_text: str, line_number: int
) -> tuple[TraceRecord, tuple[ParseDiagnostic, ...]]:
    line = _remove_line_ending(raw_text)
    if not line.strip():
        return _unstructured_record(raw_text, line_number), ()

    envelope_match = _EVENT_ENVELOPE_RE.fullmatch(line)
    if envelope_match:
        timestamp_text = envelope_match.group("timestamp")
        body = envelope_match.group("body")
        timestamp, timestamp_diagnostics = _parse_timestamp(
            timestamp_text, line_number
        )
        event_type, payload = _split_event_body(body)
        if not event_type:
            diagnostic = _diagnostic(
                line_number,
                "MISSING_EVENT_IDENTIFIER",
                "The event identifier is missing after the timestamp.",
            )
            return (
                _record(
                    raw_text,
                    line_number,
                    RecordClassification.MALFORMED,
                    timestamp,
                    None,
                    payload,
                    None,
                ),
                timestamp_diagnostics + (diagnostic,),
            )

        if not _EVENT_IDENTIFIER_RE.fullmatch(event_type):
            diagnostic = _diagnostic(
                line_number,
                "INVALID_EVENT_IDENTIFIER",
                f"Invalid event identifier: {event_type!r}.",
            )
            return (
                _record(
                    raw_text,
                    line_number,
                    RecordClassification.MALFORMED,
                    timestamp,
                    event_type,
                    payload,
                    None,
                ),
                timestamp_diagnostics + (diagnostic,),
            )

        if timestamp.local_time is None:
            return (
                _record(
                    raw_text,
                    line_number,
                    RecordClassification.MALFORMED,
                    timestamp,
                    event_type,
                    payload,
                    None,
                ),
                timestamp_diagnostics,
            )

        category = _EVENT_CATEGORIES.get(event_type)
        if category is not None:
            return (
                _record(
                    raw_text,
                    line_number,
                    RecordClassification.RECOGNIZED,
                    timestamp,
                    event_type,
                    payload,
                    category,
                ),
                timestamp_diagnostics,
            )

        diagnostic = _diagnostic(
            line_number,
            "UNKNOWN_EVENT_TYPE",
            f"Event type {event_type!r} is not in the initial event registry.",
        )
        return (
            _record(
                raw_text,
                line_number,
                RecordClassification.UNKNOWN_EVENT,
                timestamp,
                event_type,
                payload,
                None,
            ),
            timestamp_diagnostics + (diagnostic,),
        )

    if "|" in line:
        prefix, body = line.split("|", 1)
        event_type, payload = _split_event_body(body)
        if _looks_like_event_identifier(event_type, prefix):
            diagnostic_code = (
                "INVALID_TIMESTAMP" if prefix else "MALFORMED_EVENT_ENVELOPE"
            )
            message = (
                f"Could not parse event timestamp {prefix!r}."
                if prefix
                else "The event envelope is missing a timestamp."
            )
            diagnostic = _diagnostic(line_number, diagnostic_code, message)
            return (
                _record(
                    raw_text,
                    line_number,
                    RecordClassification.MALFORMED,
                    None,
                    event_type or None,
                    payload,
                    None,
                ),
                (diagnostic,),
            )

    if _TIMESTAMP_SHAPE_RE.fullmatch(line):
        diagnostic = _diagnostic(
            line_number,
            "MISSING_EVENT_SEPARATOR",
            "A timestamp-like line is missing its event separator and identifier.",
        )
        return (
            _record(
                raw_text,
                line_number,
                RecordClassification.MALFORMED,
                None,
                None,
                None,
                None,
            ),
            (diagnostic,),
        )

    return _unstructured_record(raw_text, line_number), ()


def _parse_timestamp(
    timestamp_text: str, line_number: int
) -> tuple[TraceTimestamp, tuple[ParseDiagnostic, ...]]:
    timestamp_match = re.fullmatch(
        r"(?P<clock>\d{2}:\d{2}:\d{2})\.(?P<fraction>\d+)(?:\s+\((?P<elapsed>\d+)\))?",
        timestamp_text,
    )
    if timestamp_match is None:
        return (
            TraceTimestamp(timestamp_text, None, None),
            (_diagnostic(line_number, "INVALID_TIMESTAMP", "Invalid timestamp format."),),
        )

    elapsed_text = timestamp_match.group("elapsed")
    elapsed: int | None = None
    elapsed_diagnostics: tuple[ParseDiagnostic, ...] = ()
    if elapsed_text is not None:
        if elapsed_text.isascii() and len(elapsed_text) <= MAX_NUMERIC_DIGITS:
            elapsed = int(elapsed_text)
        else:
            elapsed_diagnostics = (
                _diagnostic(
                    line_number,
                    "INVALID_ELAPSED_TIME",
                    "The elapsed time is not a number of at most "
                    f"{MAX_NUMERIC_DIGITS} ASCII digits.",
                ),
            )
    fraction = timestamp_match.group("fraction")
    try:
        hour, minute, second = (
            int(part) for part in timestamp_match.group("clock").split(":")
        )
        if len(fraction) > 6:
            raise ValueError("timestamp precision exceeds microseconds")
        local_time = time(
            hour,
            minute,
            second,
            int(fraction.ljust(6, "0")),
        )
    except ValueError as exc:
        return (
            TraceTimestamp(timestamp_text, None, elapsed),
            (
                _diagnostic(
                    line_number,
                    "INVALID_TIMESTAMP",
                    f"Invalid timestamp value: {exc}.",
                ),
            )
            + elapsed_diagnostics,
        )

    return TraceTimestamp(timestamp_text, local_time, elapsed), elapsed_diagnostics


def _split_event_body(body: str) -> tuple[str, str | None]:
    event_type, separator, payload = body.partition("|")
    return event_type, payload if separator else None


def _looks_like_event_identifier(event_type: str, prefix: str) -> bool:
    return bool(
        event_type
        and (
            _EVENT_IDENTIFIER_RE.fullmatch(event_type) is not None
            or event_type in _EVENT_CATEGORIES
            or _TIMESTAMP_SHAPE_RE.fullmatch(prefix) is not None
        )
    )


def _record(
    raw_text: str,
    line_number: int,
    classification: RecordClassification,
    timestamp: TraceTimestamp | None,
    event_type: str | None,
    payload: str | None,
    category: EventCategory | None,
) -> TraceRecord:
    return TraceRecord(
        source_line_start=line_number,
        source_line_end=line_number,
        raw_text=raw_text,
        classification=classification,
        timestamp=timestamp,
        event_type=event_type,
        payload=payload,
        category=category,
    )


def _unstructured_record(raw_text: str, line_number: int) -> TraceRecord:
    return _record(
        raw_text,
        line_number,
        RecordClassification.UNSTRUCTURED,
        None,
        None,
        None,
        None,
    )


def _diagnostic(
    line_number: int, code: str, message: str
) -> ParseDiagnostic:
    return ParseDiagnostic(
        severity=DiagnosticSeverity.WARNING,
        code=code,
        message=message,
        source_line_start=line_number,
        source_line_end=line_number,
    )


def _remove_line_ending(raw_text: str) -> str:
    if raw_text.endswith("\r\n"):
        return raw_text[:-2]
    if raw_text.endswith(("\r", "\n")):
        return raw_text[:-1]
    return raw_text
