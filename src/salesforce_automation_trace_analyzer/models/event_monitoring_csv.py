"""Generic, schema-neutral models for Event Monitoring CSV content."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum


class CsvFieldType(str, Enum):
    """Declared type of a column; metadata only, never used for conversion."""

    STRING = "STRING"
    INTEGER = "INTEGER"
    DECIMAL = "DECIMAL"
    BOOLEAN = "BOOLEAN"
    DATETIME = "DATETIME"


class CsvDiagnosticSeverity(str, Enum):
    """Severity of a CSV parsing diagnostic."""

    WARNING = "WARNING"
    ERROR = "ERROR"


class CsvDiagnosticCode(str, Enum):
    """Machine-readable identifier of a CSV parsing diagnostic."""

    ROW_WIDTH_MISMATCH = "ROW_WIDTH_MISMATCH"
    MALFORMED_CSV = "MALFORMED_CSV"
    FIELD_SIZE_LIMIT_EXCEEDED = "FIELD_SIZE_LIMIT_EXCEEDED"
    MISSING_HEADER = "MISSING_HEADER"
    DUPLICATE_HEADER = "DUPLICATE_HEADER"
    MISSING_REQUIRED_COLUMN = "MISSING_REQUIRED_COLUMN"
    UNEXPECTED_COLUMN = "UNEXPECTED_COLUMN"
    COLUMN_ORDER_MISMATCH = "COLUMN_ORDER_MISMATCH"


@dataclass(frozen=True, slots=True)
class IngestedCsv:
    """Decoded CSV content held once, with its original newline characters."""

    filename: str
    size_bytes: int | None
    encoding: str | None
    content: str


@dataclass(frozen=True, slots=True)
class CsvColumnSpec:
    """One declared column. Names match header fields exactly."""

    name: str
    required: bool = True
    field_type: CsvFieldType = CsvFieldType.STRING

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise TypeError("A CSV column name must be a string.")
        if not self.name:
            raise ValueError("A CSV column name must not be empty.")
        try:
            field_type = CsvFieldType(self.field_type)
        except (TypeError, ValueError):
            raise ValueError(
                "CSV column field_type must be a CsvFieldType value, "
                f"not {self.field_type!r}."
            ) from None
        object.__setattr__(self, "field_type", field_type)


@dataclass(frozen=True, slots=True)
class CsvSchemaManifest:
    """Caller-declared expectations for a CSV header.

    ``columns`` accepts any iterable and is stored as a tuple.
    """

    name: str
    columns: tuple[CsvColumnSpec, ...]
    allow_additional_columns: bool = True
    enforce_column_order: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.columns, Iterable):
            raise TypeError("CSV manifest columns must be CsvColumnSpec entries.")
        # A one-shot iterable would otherwise be empty after this validation.
        columns = tuple(self.columns)
        if not all(isinstance(column, CsvColumnSpec) for column in columns):
            raise TypeError("Every CSV manifest column must be a CsvColumnSpec.")
        object.__setattr__(self, "columns", columns)
        names = [column.name for column in columns]
        if len(names) != len(set(names)):
            raise ValueError("A CSV schema manifest must not repeat a column name.")


@dataclass(frozen=True, slots=True)
class CsvEvidence:
    """A location in a CSV source.

    ``record_number`` counts data records from 1 and is ``None`` for the header.
    Source lines are physical lines, 1-based and inclusive.
    """

    source_id: str
    record_number: int | None
    source_line_start: int
    source_line_end: int


@dataclass(frozen=True, slots=True)
class CsvRecord:
    """Decoded field values of one data record, in their original positions."""

    evidence: CsvEvidence
    fields: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CsvDiagnostic:
    """An issue found while parsing; ``evidence`` is ``None`` for empty input.

    ``column_name`` may hold header text from the source, which in a headerless
    file is data from the first record.
    """

    severity: CsvDiagnosticSeverity
    code: CsvDiagnosticCode
    message: str
    source_id: str
    evidence: CsvEvidence | None
    column_name: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedCsv:
    """Parser output for one CSV source.

    ``line_offsets`` holds the character offset at which each physical line
    starts, followed by the content length, so record text can be sliced from
    ``source.content`` without storing a copy per record.
    """

    source: IngestedCsv
    source_id: str
    header: tuple[str, ...]
    header_evidence: CsvEvidence
    records: tuple[CsvRecord, ...]
    diagnostics: tuple[CsvDiagnostic, ...]
    line_offsets: tuple[int, ...]
    manifest: CsvSchemaManifest | None = None
