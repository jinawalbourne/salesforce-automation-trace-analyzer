"""Small, typed domain events derived from parser records."""

from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

from .evidence import DomainTimestamp, EvidenceRef, EvidenceStatus


class EventCategory(str, Enum):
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
class ApexDetails:
    code_unit: str | None = None
    method: str | None = None
    class_id: str | None = None
    source_line: int | None = None
    type_ref: str | None = None


@dataclass(frozen=True, slots=True)
class FlowDetails:
    interview_id: str | None = None
    flow_name: str | None = None
    element_type: str | None = None
    element_name: str | None = None
    action_name: str | None = None
    message: str | None = None
    organization_id: str | None = None
    definition_id: str | None = None
    version_id: str | None = None


@dataclass(frozen=True, slots=True)
class DatabaseOperationDetails:
    operation: str | None = None
    object_type: str | None = None
    rows: int | None = None
    explicit_duration: int | None = None
    query: str | None = None
    aggregations: int | None = None


@dataclass(frozen=True, slots=True)
class ExceptionDetails:
    exception_type: str | None = None
    message: str | None = None


@dataclass(frozen=True, slots=True)
class LimitMetric:
    name: str
    used: int | None = None
    limit: int | None = None


@dataclass(frozen=True, slots=True)
class LimitUsageDetails:
    """Metrics logged on an event line itself.

    ``namespace`` is set only for a ``LIMIT_USAGE_FOR_NS`` header whose
    namespace is valid.
    """

    metrics: tuple[LimitMetric, ...] = ()
    namespace: str | None = None


@dataclass(frozen=True, slots=True)
class LimitMeasurement:
    """One indented measurement line of a ``LIMIT_USAGE_FOR_NS`` block.

    ``evidence`` is the measurement's own line. ``namespace`` is not written on
    that line: it comes from the header at ``header_evidence`` (ADR 0010).
    """

    evidence: EvidenceRef
    metric: LimitMetric
    namespace: str
    header_evidence: EvidenceRef


@dataclass(frozen=True, slots=True)
class ExecutionContextDetails:
    user_id: str | None = None
    username: str | None = None
    timezone: str | None = None
    log_level: str | None = None
    message: str | None = None


@dataclass(frozen=True, slots=True)
class PlatformEventDetails:
    event_name: str | None = None
    operation: str | None = None


EventDetails: TypeAlias = (
    ApexDetails
    | FlowDetails
    | DatabaseOperationDetails
    | ExceptionDetails
    | LimitUsageDetails
    | ExecutionContextDetails
    | PlatformEventDetails
    | None
)


@dataclass(frozen=True, slots=True)
class DomainEvent:
    evidence: EvidenceRef
    event_type: str
    category: EventCategory
    timestamp: DomainTimestamp | None
    details: EventDetails = None
    evidence_status: EvidenceStatus = EvidenceStatus.OBSERVED
