"""Load Event Monitoring CSV files into memory without parsing them."""

from __future__ import annotations

import codecs
import os
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, TypeAlias

from .models.event_monitoring_csv import IngestedCsv


class CsvIngestionError(Exception):
    """Base class for errors raised while ingesting a CSV file."""


class InvalidCsvInputError(CsvIngestionError):
    """Raised when an input is not a supported path or readable file-like object."""


class UnsupportedCsvTypeError(CsvIngestionError):
    """Raised when a filename does not have the ``.csv`` extension."""


class MissingCsvFileError(CsvIngestionError):
    """Raised when a requested local CSV file does not exist."""


class UnreadableCsvError(CsvIngestionError):
    """Raised when a local or file-like CSV input cannot be read."""


class CsvEncodingError(CsvIngestionError):
    """Raised when CSV content cannot be decoded strictly."""


class ReadableCsvFile(Protocol):
    """Minimal file-like protocol accepted by :func:`ingest_csv`."""

    def read(self, size: int = -1) -> bytes | str:
        """Return the next bytes or text from the input."""


CsvSource: TypeAlias = str | os.PathLike[str] | ReadableCsvFile


def ingest_csv(
    source: CsvSource,
    *,
    filename: str | os.PathLike[str] | None = None,
    encoding: str | None = None,
) -> IngestedCsv:
    """Read a local CSV path or compatible file-like input into memory.

    Bytes are decoded strictly as UTF-8, with or without a byte-order mark,
    unless ``encoding`` names another codec. A leading byte-order mark is not
    part of the returned content. Newline characters are returned as received,
    so a caller supplying a text stream should open it with ``newline=""``.

    Seekable file-like inputs are read from the beginning and restored to their
    original position; non-seekable inputs are read from their current position.
    A seekable input whose position cannot be recorded and rewound, such as a
    text file partly iterated with ``next()``, raises
    :class:`UnreadableCsvError` without being read. The same error is raised
    if the original position cannot be restored after reading.
    For file-like inputs, ``filename`` takes precedence over ``.name``.

    ``encoding`` decodes byte input. Text input is already decoded, so a
    requested name is only checked, and the recorded encoding is the one the
    stream declares, or ``None``.
    """

    if isinstance(source, (str, os.PathLike)):
        path = _as_path(source)
        source_filename = _validated_filename(path.name)
        raw_content: bytes | str = _read_path(path)
    else:
        source_filename = _validated_filename(
            _resolve_file_like_filename(source, filename)
        )
        raw_content = _read_file_like(source)

    if isinstance(raw_content, bytes):
        content, detected_encoding = _decode_bytes(raw_content, encoding)
        size_bytes: int | None = len(raw_content)
    else:
        content = raw_content.removeprefix("\ufeff")
        detected_encoding = _text_stream_encoding(source, encoding)
        size_bytes = None

    return IngestedCsv(
        filename=source_filename,
        size_bytes=size_bytes,
        encoding=detected_encoding,
        content=content,
    )


def _as_path(source: str | os.PathLike[str]) -> Path:
    try:
        return Path(source)
    except (TypeError, ValueError) as exc:
        raise InvalidCsvInputError("The CSV path is invalid.") from exc


def _resolve_file_like_filename(
    source: object,
    explicit_filename: str | os.PathLike[str] | None,
) -> str:
    candidate: object = explicit_filename
    if candidate is None:
        try:
            candidate = getattr(source, "name")
        except AttributeError as exc:
            raise InvalidCsvInputError(
                "A file-like input requires a filename or a .name attribute."
            ) from exc

    if isinstance(candidate, os.PathLike):
        candidate = os.fspath(candidate)
    if not isinstance(candidate, str) or not candidate.strip():
        raise InvalidCsvInputError("A file-like input requires a non-empty filename.")

    return Path(candidate).name


def _validated_filename(filename: str) -> str:
    if not filename:
        raise InvalidCsvInputError("The CSV input has no usable filename.")

    if Path(filename).suffix.lower() != ".csv":
        raise UnsupportedCsvTypeError(
            f"Unsupported file type for {filename!r}; expected .csv."
        )
    return filename


def _read_path(path: Path) -> bytes:
    try:
        with path.open("rb") as handle:
            return handle.read()
    except FileNotFoundError as exc:
        raise MissingCsvFileError(f"CSV file not found: {path}") from exc
    except (OSError, ValueError) as exc:
        raise UnreadableCsvError(f"Could not read CSV file: {path}") from exc


def _read_file_like(source: object) -> bytes | str:
    read = getattr(source, "read", None)
    if not callable(read):
        raise InvalidCsvInputError(
            "File-like CSV inputs must provide a callable .read() method."
        )

    original_position: int | None = None
    if _is_seekable(source):
        try:
            original_position = source.tell()  # type: ignore[attr-defined]
            source.seek(0)  # type: ignore[attr-defined]
        except (OSError, ValueError, AttributeError) as exc:
            # Reading from wherever the stream happens to be would drop content.
            raise UnreadableCsvError(
                "Could not record and rewind the position of the seekable CSV "
                "input. Pass a freshly opened stream or its bytes."
            ) from exc

    try:
        value = _read_content(read)
    except BaseException as error:
        if original_position is not None:
            try:
                source.seek(original_position)  # type: ignore[attr-defined]
            except Exception as restore_error:
                # The read failure stays primary; record this one alongside it.
                error.add_note(
                    "The original stream position could not be restored either: "
                    f"{restore_error!r}"
                )
        raise

    if original_position is not None:
        try:
            source.seek(original_position)  # type: ignore[attr-defined]
        except Exception as exc:
            raise UnreadableCsvError(
                "The CSV content was read, but the original position of the "
                "stream could not be restored."
            ) from exc
    return value


def _read_content(read: Callable[[], object]) -> bytes | str:
    try:
        value = read()
    except UnicodeError as exc:
        raise CsvEncodingError(
            "The text stream could not decode the CSV content."
        ) from exc
    except Exception as exc:
        raise UnreadableCsvError("Could not read the file-like CSV input.") from exc

    if not isinstance(value, (bytes, str)):
        raise InvalidCsvInputError(
            "File-like .read() must return bytes or str; "
            f"received {type(value).__name__}."
        )
    return value


def _is_seekable(source: object) -> bool:
    seekable = getattr(source, "seekable", None)
    if callable(seekable):
        try:
            return bool(seekable())
        except (OSError, ValueError, AttributeError):
            return False
    return callable(getattr(source, "seek", None)) and callable(
        getattr(source, "tell", None)
    )


def _decode_bytes(data: bytes, requested_encoding: str | None) -> tuple[str, str]:
    canonical_encoding = (
        "utf-8"
        if requested_encoding is None
        else _canonical_encoding(requested_encoding)
    )
    if canonical_encoding == "utf-8" and data.startswith(codecs.BOM_UTF8):
        canonical_encoding = "utf-8-sig"

    try:
        content = data.decode(canonical_encoding)
    except LookupError as exc:
        # codecs.lookup() also finds byte-to-byte codecs such as base64.
        raise CsvEncodingError(
            f"Not a text encoding: {requested_encoding!r}."
        ) from exc
    except UnicodeError as exc:
        raise CsvEncodingError(
            f"CSV content could not be decoded as {canonical_encoding!r}."
        ) from exc

    if canonical_encoding != "utf-8-sig":
        content = content.removeprefix("\ufeff")
    return content, canonical_encoding


def _canonical_encoding(encoding: str) -> str:
    try:
        return codecs.lookup(encoding).name
    except LookupError as exc:
        raise CsvEncodingError(f"Unknown CSV encoding: {encoding!r}.") from exc


def _text_stream_encoding(source: object, requested_encoding: str | None) -> str | None:
    if requested_encoding is not None:
        _canonical_encoding(requested_encoding)  # Reject unknown names.

    # The text is already decoded, so only the stream can say which codec ran.
    declared_encoding = getattr(source, "encoding", None)
    if isinstance(declared_encoding, str) and declared_encoding:
        try:
            return _canonical_encoding(declared_encoding)
        except CsvEncodingError:
            return None
    return None
