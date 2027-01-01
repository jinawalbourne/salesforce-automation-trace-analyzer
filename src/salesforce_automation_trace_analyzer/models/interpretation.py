"""Interpretation output and complete parser-record accountability."""

from dataclasses import dataclass
from enum import Enum

from .evidence import EvidenceRef, SourceIdentity
from .events import DomainEvent, LimitMeasurement


class RecordDisposition(str, Enum):
    INTERPRETED_EVENT = "INTERPRETED_EVENT"
    INCOMPLETE_EVENT = "INCOMPLETE_EVENT"
    UNKNOWN_EVENT = "UNKNOWN_EVENT"
    MALFORMED = "MALFORMED"
    UNSTRUCTURED = "UNSTRUCTURED"
    LIMIT_MEASUREMENT = "LIMIT_MEASUREMENT"


@dataclass(frozen=True, slots=True)
class RecordInterpretation:
    """The interpretation of one parser record.

    A ``LIMIT_MEASUREMENT`` record holds a measurement and no event; no other
    record holds a measurement.
    """

    evidence: EvidenceRef
    disposition: RecordDisposition
    event: DomainEvent | None = None
    issues: tuple["DomainValidationIssue", ...] = ()
    measurement: LimitMeasurement | None = None

    def __post_init__(self) -> None:
        is_measurement = self.disposition is RecordDisposition.LIMIT_MEASUREMENT
        if is_measurement != (self.measurement is not None):
            raise ValueError(
                "A LIMIT_MEASUREMENT record and a measurement require each other."
            )
        if is_measurement and self.event is not None:
            raise ValueError("A LIMIT_MEASUREMENT record cannot hold an event.")


@dataclass(frozen=True, slots=True)
class InterpretedTrace:
    """One interpretation entry for every parser record, in source order."""

    source: SourceIdentity
    records: tuple[RecordInterpretation, ...]
    diagnostics: tuple["DomainDiagnostic", ...] = ()

    @property
    def events(self) -> tuple[DomainEvent, ...]:
        return tuple(record.event for record in self.records if record.event is not None)

    @property
    def issues(self) -> tuple["DomainValidationIssue", ...]:
        return tuple(issue for record in self.records for issue in record.issues)

    @property
    def uninterpreted_records(self) -> tuple[EvidenceRef, ...]:
        return tuple(
            record.evidence
            for record in self.records
            if record.disposition
            in {
                RecordDisposition.UNKNOWN_EVENT,
                RecordDisposition.MALFORMED,
                RecordDisposition.UNSTRUCTURED,
            }
        )


from .results import DomainDiagnostic, DomainValidationIssue  # noqa: E402  (type cycle only)
