"""Models for Salesforce-specific interpretation of Event Monitoring records.

Source values are left out of every ``repr`` here because they can hold session
keys, login keys, IP addresses, and identifiers. The values remain available as
attributes.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum

from .event_monitoring_csv import CsvDiagnostic, CsvEvidence
from .evidence import EvidenceStatus
from .results import FindingSeverity


class EventRecordDisposition(str, Enum):
    """What interpretation could establish about one CSV record."""

    APEX_EXECUTION = "APEX_EXECUTION"
    QUEUED_EXECUTION = "QUEUED_EXECUTION"
    OTHER_EVENT_TYPE = "OTHER_EVENT_TYPE"
    MISSING_EVENT_TYPE = "MISSING_EVENT_TYPE"
    WIDTH_MISMATCH = "WIDTH_MISMATCH"


class FieldState(str, Enum):
    """Why a column of a record does or does not have a usable value."""

    PRESENT = "PRESENT"
    BLANK = "BLANK"
    MISSING = "MISSING"
    INVALID = "INVALID"
    UNMAPPED = "UNMAPPED"


class InterpretationIssueCode(str, Enum):
    """Machine-readable identifier of an interpretation issue."""

    MISSING_COLUMN = "MISSING_COLUMN"
    ADDITIONAL_COLUMN = "ADDITIONAL_COLUMN"
    INVALID_VALUE = "INVALID_VALUE"
    UNRECOGNIZED_EVENT_TYPE = "UNRECOGNIZED_EVENT_TYPE"
    UNDOCUMENTED_QUIDDITY = "UNDOCUMENTED_QUIDDITY"


@dataclass(frozen=True, slots=True)
class InterpretationIssue:
    """An interpretation-level issue, distinct from a parser diagnostic.

    File-level issues carry the header evidence. ``column_name`` can be header
    text from the source, which in a headerless file is data.
    """

    severity: FindingSeverity
    code: InterpretationIssueCode
    message: str
    source_id: str
    evidence: CsvEvidence
    column_name: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Quiddity:
    """A raw ``QUIDDITY`` code; ``meaning`` is ``None`` if it is undocumented."""

    code: str = field(repr=False)
    meaning: str | None


@dataclass(frozen=True, slots=True)
class ApexExecutionEvent:
    """One ApexExecution record, one attribute per known column.

    An attribute is ``None`` when the column is missing, blank, or invalid;
    :meth:`InterpretedEventLog.field_state` tells these apart.
    """

    evidence: CsvEvidence
    event_type: str | None = field(repr=False)
    timestamp: str | None = field(repr=False)
    request_id: str | None = field(repr=False)
    organization_id: str | None = field(repr=False)
    user_id: str | None = field(repr=False)
    run_time: Decimal | None = field(repr=False)
    cpu_time: Decimal | None = field(repr=False)
    uri: str | None = field(repr=False)
    session_key: str | None = field(repr=False)
    login_key: str | None = field(repr=False)
    exec_time: Decimal | None = field(repr=False)
    db_total_time: Decimal | None = field(repr=False)
    callout_time: Decimal | None = field(repr=False)
    number_soql_queries: Decimal | None = field(repr=False)
    entry_point: str | None = field(repr=False)
    quiddity: Quiddity | None = field(repr=False)
    is_long_running_request: bool | None = field(repr=False)
    bot_id: str | None = field(repr=False)
    bot_session_id: str | None = field(repr=False)
    planner_id: str | None = field(repr=False)
    timestamp_derived: datetime | None = field(repr=False)
    user_id_derived: str | None = field(repr=False)
    client_ip: str | None = field(repr=False)
    uri_id_derived: str | None = field(repr=False)
    status: EvidenceStatus = EvidenceStatus.OBSERVED


@dataclass(frozen=True, slots=True)
class QueuedExecutionEvent:
    """One QueuedExecution record, one attribute per known column.

    An attribute is ``None`` when the column is missing, blank, or invalid;
    :meth:`InterpretedEventLog.field_state` tells these apart.

    ``request_id`` and ``job_id`` are opaque strings. No outcome or kind of job
    is derived, so a blank ``REQUEST_STATUS`` says nothing about success. Times
    carry no assumed unit.
    """

    evidence: CsvEvidence
    event_type: str | None = field(repr=False)
    timestamp: str | None = field(repr=False)
    request_id: str | None = field(repr=False)
    organization_id: str | None = field(repr=False)
    user_id: str | None = field(repr=False)
    run_time: Decimal | None = field(repr=False)
    cpu_time: Decimal | None = field(repr=False)
    uri: str | None = field(repr=False)
    session_key: str | None = field(repr=False)
    login_key: str | None = field(repr=False)
    user_type: str | None = field(repr=False)
    request_status: str | None = field(repr=False)
    db_total_time: Decimal | None = field(repr=False)
    job_id: str | None = field(repr=False)
    entry_point: str | None = field(repr=False)
    timestamp_derived: datetime | None = field(repr=False)
    user_id_derived: str | None = field(repr=False)
    client_ip: str | None = field(repr=False)
    uri_id_derived: str | None = field(repr=False)
    status: EvidenceStatus = EvidenceStatus.OBSERVED


InterpretedEvent = ApexExecutionEvent | QueuedExecutionEvent

# Dispositions not listed here hold no event.
_EVENT_CLASSES = {
    EventRecordDisposition.APEX_EXECUTION: ApexExecutionEvent,
    EventRecordDisposition.QUEUED_EXECUTION: QueuedExecutionEvent,
}


@dataclass(frozen=True, slots=True)
class EventRecord:
    """The interpretation entry for one CSV record.

    ``raw_values`` are the decoded fields unchanged, in their original
    positions. ``invalid_columns`` names known columns that failed conversion.
    ``event`` is set only for the ``APEX_EXECUTION`` and ``QUEUED_EXECUTION``
    dispositions, with the matching class. Any other pairing raises
    ``ValueError``, as does a ``disposition`` that is not an
    ``EventRecordDisposition``; strings are not converted.
    """

    evidence: CsvEvidence
    disposition: EventRecordDisposition
    raw_values: tuple[str, ...] = field(repr=False)
    invalid_columns: tuple[str, ...] = ()
    event: InterpretedEvent | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.disposition, EventRecordDisposition):
            # Type name only: the rejected value could hold source data.
            raise ValueError(
                "EventRecord disposition must be an EventRecordDisposition, "
                f"not {type(self.disposition).__name__}."
            )
        expected = _EVENT_CLASSES.get(self.disposition, type(None))
        if not isinstance(self.event, expected):
            # Class names only: an event or raw value could hold source data.
            raise ValueError(
                f"A record with disposition {self.disposition.value} cannot hold "
                f"{type(self.event).__name__}."
            )


@dataclass(frozen=True, slots=True)
class InterpretedEventLog:
    """Interpretation of one parsed CSV source, with one entry per record.

    ``target_event_type`` is the ``EVENT_TYPE`` value the source was interpreted
    as. It is set even when no record has that value, or there are no records.

    The source text is not held here. Keep the ``ParsedCsv`` to resolve a
    record's evidence with ``record_text()``.
    """

    source_id: str
    filename: str
    target_event_type: str
    header: tuple[str, ...] = field(repr=False)
    header_evidence: CsvEvidence
    records: tuple[EventRecord, ...]
    additional_columns: tuple[str, ...] = field(repr=False)
    parser_diagnostics: tuple[CsvDiagnostic, ...] = field(repr=False)
    issues: tuple[InterpretationIssue, ...]

    def raw_value(self, record: EventRecord, column_name: str) -> str | None:
        """Return the unchanged source value of a column.

        ``None`` means there is no value to map: the column is not in the
        header, or the record's width differs from the header's.

        Raises ``ValueError`` if ``record`` is not one of this log's
        ``records``.
        """

        self._require_own(record)
        if (
            column_name not in self.header
            or record.disposition is EventRecordDisposition.WIDTH_MISMATCH
        ):
            return None
        return record.raw_values[self.header.index(column_name)]

    def field_state(self, record: EventRecord, column_name: str) -> FieldState:
        """Describe a column of a record.

        Values are only validated in records that hold an ``event``, so
        ``PRESENT`` in any other record means non-blank.

        Raises ``ValueError`` if ``record`` is not one of this log's
        ``records``.
        """

        self._require_own(record)
        if column_name not in self.header:
            return FieldState.MISSING
        value = self.raw_value(record, column_name)
        if value is None:
            return FieldState.UNMAPPED
        if value == "":
            return FieldState.BLANK
        if column_name in record.invalid_columns:
            return FieldState.INVALID
        return FieldState.PRESENT

    def _require_own(self, record: EventRecord) -> None:
        # Identity, not equality or source ID: another log can reuse the ID and
        # hold an equal record under a different header. parse_csv() numbers
        # records from 1, which usually locates the candidate without a search.
        position = (record.evidence.record_number or 0) - 1
        if 0 <= position < len(self.records) and self.records[position] is record:
            return
        # Filtered, reordered, or partial records do not sit at that position.
        if any(item is record for item in self.records):
            return
        raise ValueError(
            f"Record {record.evidence.record_number} of source "
            f"{record.evidence.source_id!r} does not belong to this log of "
            f"source {self.source_id!r}; pass an entry of its records."
        )
