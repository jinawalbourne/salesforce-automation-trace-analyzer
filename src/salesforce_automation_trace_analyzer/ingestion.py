"""Load Salesforce trace logs into in-memory, testable data structures."""

from __future__ import annotations

import codecs
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeAlias


class IngestionError(Exception):
    """Base class for errors raised while ingesting a log."""


class InvalidLogInputError(IngestionError):
    """Raised when an input is not a supported path or readable file-like object."""


class UnsupportedLogTypeError(IngestionError):
    """Raised when a filename does not have a supported log extension."""


class MissingLogFileError(IngestionError):
    """Raised when a requested local log file does not exist."""


class UnreadableLogError(IngestionError):
    """Raised when a local or file-like log cannot be read."""


class LogEncodingError(IngestionError):
    """Raised when log bytes cannot be decoded with the supported encodings."""


class ReadableLogFile(Protocol):
    """Minimal file-like protocol accepted by :func:`ingest_log`."""

    def read(self, size: int = -1) -> bytes | str:
        """Return the next bytes or text from the input."""


LogSource: TypeAlias = str | os.PathLike[str] | ReadableLogFile


@dataclass(frozen=True, slots=True)
class LogMetadata:
    """Metadata collected while loading a log."""

    filename: str
    size_bytes: int | None
    encoding: str | None


@dataclass(frozen=True, slots=True)
class IngestedLog:
    """Original decoded log content and its ordered lines."""

    metadata: LogMetadata
    content: str
    lines: tuple[str, ...]


_SUPPORTED_EXTENSIONS = frozenset({".log", ".txt"})


def ingest_log(
    source: LogSource,
    *,
    filename: str | os.PathLike[str] | None = None,
    encoding: str | None = None,
) -> IngestedLog:
    """Read a local log path or compatible file-like input into memory.

    String and path-like inputs are interpreted as local paths. File-like
    inputs may return either ``bytes`` or ``str`` from ``read()``. Seekable
    file-like inputs are read from the beginning and restored to their original
    position; non-seekable inputs are read from their current position.
    """

    if isinstance(source, (str, os.PathLike)):
        path = _as_path(source)
        source_filename = _validated_filename(path.name)
        raw_content = _read_path(path)
        content, detected_encoding = _decode_bytes(raw_content, encoding)
        size_bytes: int | None = len(raw_content)
    else:
        source_filename = _validated_filename(
            _resolve_file_like_filename(source, filename)
        )
        raw_content = _read_file_like(source)
        if isinstance(raw_content, bytes):
            content, detected_encoding = _decode_bytes(raw_content, encoding)
            size_bytes = len(raw_content)
        else:
            content = raw_content
            detected_encoding = _text_stream_encoding(source, encoding)
            size_bytes = None

    return IngestedLog(
        metadata=LogMetadata(
            filename=source_filename,
            size_bytes=size_bytes,
            encoding=detected_encoding,
        ),
        content=content,
        lines=tuple(content.splitlines(keepends=True)),
    )


def _as_path(source: str | os.PathLike[str]) -> Path:
    try:
        return Path(source)
    except (TypeError, ValueError) as exc:
        raise InvalidLogInputError("The log path is invalid.") from exc


def _resolve_file_like_filename(
    source: object,
    explicit_filename: str | os.PathLike[str] | None,
) -> str:
    candidate: object = explicit_filename
    if candidate is None:
        try:
            candidate = getattr(source, "name")
        except AttributeError as exc:
            raise InvalidLogInputError(
                "A file-like input requires a filename or a .name attribute."
            ) from exc

    if isinstance(candidate, os.PathLike):
        candidate = os.fspath(candidate)
    if not isinstance(candidate, str) or not candidate.strip():
        raise InvalidLogInputError(
            "A file-like input requires a non-empty filename."
        )

    return Path(candidate).name


def _validated_filename(filename: str) -> str:
    if not filename:
        raise InvalidLogInputError("The log input has no usable filename.")

    extension = Path(filename).suffix.lower()
    if extension not in _SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(_SUPPORTED_EXTENSIONS))
        raise UnsupportedLogTypeError(
            f"Unsupported log type for {filename!r}; expected {supported}."
        )
    return filename


def _read_path(path: Path) -> bytes:
    try:
        with path.open("rb") as handle:
            return handle.read()
    except FileNotFoundError as exc:
        raise MissingLogFileError(f"Log file not found: {path}") from exc
    except (OSError, ValueError) as exc:
        raise UnreadableLogError(f"Could not read log file: {path}") from exc


def _read_file_like(source: object) -> bytes | str:
    read = getattr(source, "read", None)
    if not callable(read):
        raise InvalidLogInputError(
            "File-like log inputs must provide a callable .read() method."
        )

    original_position: int | None = None
    moved_to_start = False
    if _is_seekable(source):
        try:
            original_position = source.tell()  # type: ignore[attr-defined]
            source.seek(0)  # type: ignore[attr-defined]
            moved_to_start = True
        except (OSError, ValueError, AttributeError):
            original_position = None

    try:
        try:
            value = read()
        except Exception as exc:
            raise UnreadableLogError(
                "Could not read the file-like log input."
            ) from exc

        if not isinstance(value, (bytes, str)):
            raise InvalidLogInputError(
                "File-like .read() must return bytes or str; "
                f"received {type(value).__name__}."
            )
        return value
    finally:
        if moved_to_start and original_position is not None:
            try:
                source.seek(original_position)  # type: ignore[attr-defined]
            except (OSError, ValueError, AttributeError):
                pass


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
    if requested_encoding is not None:
        canonical_encoding = _canonical_encoding(requested_encoding)
        try:
            return data.decode(requested_encoding), canonical_encoding
        except UnicodeDecodeError as exc:
            raise LogEncodingError(
                f"Log content could not be decoded as {requested_encoding!r}."
            ) from exc

    bom_encodings = (
        (codecs.BOM_UTF32_LE, "utf-32"),
        (codecs.BOM_UTF32_BE, "utf-32"),
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    )
    for bom, bom_encoding in bom_encodings:
        if data.startswith(bom):
            try:
                return data.decode(bom_encoding), bom_encoding
            except UnicodeDecodeError as exc:
                raise LogEncodingError(
                    f"Log content has an invalid {bom_encoding} byte-order mark."
                ) from exc

    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252"), "cp1252"
        except UnicodeDecodeError as cp1252_error:
            raise LogEncodingError(
                "Log content could not be decoded as UTF-8 or Windows-1252."
            ) from cp1252_error


def _canonical_encoding(encoding: str) -> str:
    try:
        return codecs.lookup(encoding).name
    except LookupError as exc:
        raise LogEncodingError(f"Unknown log encoding: {encoding!r}.") from exc


def _text_stream_encoding(source: object, requested_encoding: str | None) -> str | None:
    if requested_encoding is not None:
        return _canonical_encoding(requested_encoding)

    declared_encoding = getattr(source, "encoding", None)
    if isinstance(declared_encoding, str) and declared_encoding:
        try:
            return _canonical_encoding(declared_encoding)
        except LogEncodingError:
            return declared_encoding
    return None
