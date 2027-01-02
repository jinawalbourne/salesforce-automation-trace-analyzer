"""Validation, analysis observations, and deterministic result models."""

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .evidence import DomainTimestamp, EvidenceRef, EvidenceStatus, SourceIdentity
from .events import EventDetails, ExecutionContextDetails, LimitMetric


class FindingSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class DiagnosticSeverity(str, Enum):
    """Severity of a preserved parser or domain diagnostic."""

    INFO = "INFO"
    WARNING = "WARNING"


class FindingCode(str, Enum):
    PARSER_DIAGNOSTIC = "PARSER_DIAGNOSTIC"
    DOMAIN_VALIDATION_ISSUE = "DOMAIN_VALIDATION_ISSUE"
    INCOMPLETE_EVENT = "INCOMPLETE_EVENT"
    EXPLICIT_EXCEPTION = "EXPLICIT_EXCEPTION"
    EXPLICIT_FATAL_ERROR = "EXPLICIT_FATAL_ERROR"
    FLOW_ELEMENT_FAILURE = "FLOW_ELEMENT_FAILURE"
    HIGH_LIMIT_USAGE = "HIGH_LIMIT_USAGE"


class ExecutionOutcome(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class DomainValidationIssue:
    evidence: EvidenceRef
    code: str
    message: str
    severity: FindingSeverity = FindingSeverity.WARNING


@dataclass(frozen=True, slots=True)
class DomainDiagnostic:
    """Parser-independent diagnostic with its exact source span."""

    evidence: EvidenceRef
    severity: DiagnosticSeverity
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class AnalysisFinding:
    code: FindingCode
    evidence: EvidenceRef | None
    message: str
    severity: FindingSeverity
    evidence_status: EvidenceStatus = EvidenceStatus.OBSERVED


@dataclass(frozen=True, slots=True)
class DiagnosticGroup:
    """Parser diagnostic findings that share a source and wording, for display.

    A group is not a finding and is not part of a report (ADR 0013).
    ``evidence`` holds one entry per grouped finding, in the order given.
    ``source_id`` and an entry are ``None`` only for a finding without evidence.
    """

    source_id: str | None
    severity: FindingSeverity
    evidence_status: EvidenceStatus
    message: str
    evidence: tuple[EvidenceRef | None, ...]


@dataclass(frozen=True, slots=True)
class AnalysisReport:
    """Composed Milestone 3 summaries and Milestone 4 findings."""

    sources: tuple[SourceIdentity, ...]
    event_counts: "EventCountSummary"
    timeline: "TimelineSummary"
    failures: "FailureSummary"
    database_operations: "DatabaseSummary"
    limit_usage: "LimitUsageSummary"
    execution_context: "ExecutionContextSummary"
    findings: tuple[AnalysisFinding, ...]
    parser_diagnostic_count: int
    domain_validation_issue_count: int


@dataclass(frozen=True, slots=True)
class EventCountSummary:
    total_records: int
    interpreted_events: int
    complete_events: int
    incomplete_events: int
    counts_by_disposition: Mapping[str, int]
    counts_by_event_type: Mapping[str, int]
    counts_by_category: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    evidence: EvidenceRef
    disposition: str
    event_type: str | None
    timestamp: DomainTimestamp | None
    details: EventDetails = None


@dataclass(frozen=True, slots=True)
class SourceTimeline:
    source: SourceIdentity
    entries: tuple[TimelineEntry, ...]


@dataclass(frozen=True, slots=True)
class TimelineSummary:
    sources: tuple[SourceTimeline, ...]


@dataclass(frozen=True, slots=True)
class FailureObservation:
    evidence: EvidenceRef
    event_type: str
    outcome: ExecutionOutcome
    message: str | None


@dataclass(frozen=True, slots=True)
class FailureSummary:
    observations: tuple[FailureObservation, ...]


@dataclass(frozen=True, slots=True)
class DatabaseOperationObservation:
    evidence: EvidenceRef
    event_type: str
    operation: str | None
    object_type: str | None
    rows: int | None
    explicit_duration: int | None
    query: str | None = None
    aggregations: int | None = None


@dataclass(frozen=True, slots=True)
class DatabaseSummary:
    observations: tuple[DatabaseOperationObservation, ...]


@dataclass(frozen=True, slots=True)
class LimitUsageObservation:
    """Limit usage read from one source line.

    ``header_evidence`` is set only for a measurement line, whose namespace
    comes from that header.
    """

    evidence: EvidenceRef
    event_type: str
    metrics: tuple[LimitMetric, ...]
    namespace: str | None = None
    header_evidence: EvidenceRef | None = None


@dataclass(frozen=True, slots=True)
class LimitUsageSummary:
    observations: tuple[LimitUsageObservation, ...]


@dataclass(frozen=True, slots=True)
class ExecutionContextSummary:
    observations: tuple["ExecutionContextObservation", ...]


@dataclass(frozen=True, slots=True)
class ExecutionContextObservation:
    evidence: EvidenceRef
    details: ExecutionContextDetails


def immutable_counts(values: dict[str, int]) -> Mapping[str, int]:
    """Return a read-only, deterministically ordered count mapping."""

    return MappingProxyType(dict(sorted(values.items())))
