"""Evidence and timestamp primitives independent of parser internals."""

from dataclasses import dataclass
from datetime import time
from enum import Enum


class EvidenceStatus(str, Enum):
    """Epistemic status of a statement about examined evidence."""

    OBSERVED = "OBSERVED"
    INFERRED = "INFERRED"
    NOT_OBSERVED = "NOT_OBSERVED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class SourceIdentity:
    """Caller-owned identity for one parsed source."""

    source_id: str
    filename: str | None = None


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    """A location in a source; raw text is resolved outside domain models."""

    source_id: str
    source_line_start: int
    source_line_end: int


@dataclass(frozen=True, slots=True)
class DomainTimestamp:
    """Timestamp values copied from parser evidence without invented context."""

    raw_text: str
    local_time: time | None
    elapsed_nanoseconds: int | None
