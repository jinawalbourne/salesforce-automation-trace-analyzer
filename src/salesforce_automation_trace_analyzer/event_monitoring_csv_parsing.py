"""Parse Event Monitoring CSV content without schema-specific interpretation."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator

from .models.event_monitoring_csv import (
    CsvDiagnostic,
    CsvDiagnosticCode,
    CsvDiagnosticSeverity,
    CsvEvidence,
    CsvRecord,
    CsvSchemaManifest,
    IngestedCsv,
    ParsedCsv,
)


class CsvParsingError(Exception):
    """Raised when CSV content cannot be parsed into a trustworthy result."""

    def __init__(self, diagnostics: tuple[CsvDiagnostic, ...]) -> None:
        super().__init__("; ".join(item.message for item in diagnostics))
        self.diagnostics = diagnostics

    def __reduce__(self):
        # The default rebuilds from ``args``, which holds only the message.
        return (type(self), (self.diagnostics,), self.__dict__)

    @property
    def diagnostic(self) -> CsvDiagnostic:
        """The first diagnostic that caused the failure."""

        return self.diagnostics[0]


class MalformedCsvError(CsvParsingError):
    """Raised when record boundaries cannot be recovered safely."""


class CsvSchemaError(CsvParsingError):
    """Raised when the header is missing, ambiguous, or violates the manifest."""


def parse_csv(
    source: IngestedCsv,
    *,
    source_id: str,
    manifest: CsvSchemaManifest | None = None,
) -> ParsedCsv:
    """Parse an :class:`IngestedCsv` whose first record is its header.

    Every data record is retained with its decoded fields in original positions.
    A record whose width differs from the header is kept unchanged and reported
    with a warning. Physical lines end at CR, LF, or CRLF only.

    Raises :class:`MalformedCsvError` for CSV the strict parser rejects and
    :class:`CsvSchemaError` for an unusable header. Neither returns partial
    results. Fields are limited by :func:`csv.field_size_limit`, which this
    function reads but never changes.
    """

    if not source_id:
        raise ValueError("A CSV source requires a non-empty source ID.")

    line_offsets = [0]
    reader = csv.reader(
        _physical_lines(source.content, line_offsets),
        delimiter=",",
        quotechar='"',
        doublequote=True,
        skipinitialspace=False,
        strict=True,
    )

    header_row = _next_row(reader, source_id, record_number=None)
    if not header_row:
        evidence = (
            None
            if header_row is None
            else CsvEvidence(source_id, None, 1, reader.line_num)
        )
        message = (
            "The CSV content is empty, so there is no header record."
            if header_row is None
            else "The first line is blank; the header record must be on line 1."
        )
        raise CsvSchemaError(
            (
                _error(
                    CsvDiagnosticCode.MISSING_HEADER,
                    message,
                    source_id,
                    evidence,
                ),
            )
        )

    header = tuple(header_row)
    header_evidence = CsvEvidence(source_id, None, 1, reader.line_num)
    header_errors = _duplicate_header_errors(header, header_evidence)
    if not header_errors and manifest is not None:
        header_errors = _manifest_errors(header, header_evidence, manifest)
    if header_errors:
        raise CsvSchemaError(header_errors)

    records: list[CsvRecord] = []
    diagnostics: list[CsvDiagnostic] = []
    while True:
        record_number = len(records) + 1
        line_start = reader.line_num + 1
        row = _next_row(reader, source_id, record_number=record_number)
        if row is None:
            break

        evidence = CsvEvidence(source_id, record_number, line_start, reader.line_num)
        records.append(CsvRecord(evidence=evidence, fields=tuple(row)))
        if len(row) != len(header):
            diagnostics.append(
                CsvDiagnostic(
                    severity=CsvDiagnosticSeverity.WARNING,
                    code=CsvDiagnosticCode.ROW_WIDTH_MISMATCH,
                    message=(
                        f"Record {record_number} has {len(row)} fields; "
                        f"the header has {len(header)}."
                    ),
                    source_id=source_id,
                    evidence=evidence,
                )
            )

    return ParsedCsv(
        source=source,
        source_id=source_id,
        header=header,
        header_evidence=header_evidence,
        records=tuple(records),
        diagnostics=tuple(diagnostics),
        line_offsets=tuple(line_offsets),
        manifest=manifest,
    )


def record_text(parsed: ParsedCsv, evidence: CsvEvidence) -> str:
    """Return the decoded source text spanned by ``evidence``, newlines included.

    Raises ``ValueError`` when the evidence belongs to another source or its
    line span is outside the parsed content.
    """

    if evidence.source_id != parsed.source_id:
        raise ValueError(
            f"Evidence for source {evidence.source_id!r} cannot be resolved "
            f"against source {parsed.source_id!r}."
        )
    line_count = len(parsed.line_offsets) - 1
    if not 1 <= evidence.source_line_start <= evidence.source_line_end <= line_count:
        raise ValueError(
            f"Lines {evidence.source_line_start}-{evidence.source_line_end} are "
            f"outside the {line_count}-line source."
        )

    start = parsed.line_offsets[evidence.source_line_start - 1]
    end = parsed.line_offsets[evidence.source_line_end]
    return parsed.source.content[start:end]


def _physical_lines(content: str, line_offsets: list[int]) -> Iterator[str]:
    # str.splitlines() also breaks on characters such as form feed and U+2028,
    # which are ordinary field data in CSV.
    for line in io.StringIO(content, newline=""):
        line_offsets.append(line_offsets[-1] + len(line))
        yield line


def _next_row(
    reader, source_id: str, *, record_number: int | None
) -> list[str] | None:
    line_start = reader.line_num + 1
    try:
        return next(reader, None)
    except csv.Error as exc:
        label = "the header" if record_number is None else f"record {record_number}"
        location = f"{label} at lines {line_start}-{reader.line_num}"
        # csv raises one exception type, so only its text identifies the limit.
        if "field larger than field limit" in str(exc):
            code = CsvDiagnosticCode.FIELD_SIZE_LIMIT_EXCEEDED
            message = (
                f"A field in {location} is longer than the CSV field-size limit "
                f"of {csv.field_size_limit()} characters. An unclosed quote can "
                "also cause this."
            )
        else:
            code = CsvDiagnosticCode.MALFORMED_CSV
            message = f"Could not parse {location}: {exc}."
        evidence = CsvEvidence(source_id, record_number, line_start, reader.line_num)
        raise MalformedCsvError(
            (_error(code, message, source_id, evidence),)
        ) from exc


def _duplicate_header_errors(
    header: tuple[str, ...], evidence: CsvEvidence
) -> tuple[CsvDiagnostic, ...]:
    positions: dict[str, list[str]] = {}
    for position, name in enumerate(header, start=1):
        positions.setdefault(name, []).append(str(position))

    # Messages give positions only: without a header row, "names" are data.
    return tuple(
        _error(
            CsvDiagnosticCode.DUPLICATE_HEADER,
            f"Header columns {', '.join(found[:-1])} and {found[-1]} "
            "have the same name.",
            evidence.source_id,
            evidence,
            name,
        )
        for name, found in positions.items()
        if len(found) > 1
    )


def _manifest_errors(
    header: tuple[str, ...],
    evidence: CsvEvidence,
    manifest: CsvSchemaManifest,
) -> tuple[CsvDiagnostic, ...]:
    positions = {name: position for position, name in enumerate(header)}
    declared = {column.name for column in manifest.columns}

    errors = [
        _error(
            CsvDiagnosticCode.MISSING_REQUIRED_COLUMN,
            f"Required column {column.name!r} is missing.",
            evidence.source_id,
            evidence,
            column.name,
        )
        for column in manifest.columns
        if column.required and column.name not in positions
    ]

    if not manifest.allow_additional_columns:
        errors.extend(
            _error(
                CsvDiagnosticCode.UNEXPECTED_COLUMN,
                f"Header column {position} is not declared by the manifest.",
                evidence.source_id,
                evidence,
                name,
            )
            for position, name in enumerate(header, start=1)
            if name not in declared
        )

    if manifest.enforce_column_order:
        present = [
            column.name for column in manifest.columns if column.name in positions
        ]
        for previous, current in zip(present, present[1:]):
            if positions[current] < positions[previous]:
                errors.append(
                    _error(
                        CsvDiagnosticCode.COLUMN_ORDER_MISMATCH,
                        f"Column {current!r} must follow column {previous!r}.",
                        evidence.source_id,
                        evidence,
                        current,
                    )
                )

    return tuple(errors)


def _error(
    code: CsvDiagnosticCode,
    message: str,
    source_id: str,
    evidence: CsvEvidence | None,
    column_name: str | None = None,
) -> CsvDiagnostic:
    return CsvDiagnostic(
        severity=CsvDiagnosticSeverity.ERROR,
        code=code,
        message=message,
        source_id=source_id,
        evidence=evidence,
        column_name=column_name,
    )
