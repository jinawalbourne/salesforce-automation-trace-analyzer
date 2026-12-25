from __future__ import annotations

import io
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.ingestion import (
    IngestedLog,
    InvalidLogInputError,
    LogEncodingError,
    MissingLogFileError,
    UnreadableLogError,
    UnsupportedLogTypeError,
    ingest_log,
)


def test_ingests_log_path_and_preserves_content_and_line_order(tmp_path: Path) -> None:
    content = "first\r\nsecond\n\nlast"
    path = tmp_path / "trace.log"
    path.write_bytes(content.encode("utf-8"))

    result = ingest_log(path)

    assert isinstance(result, IngestedLog)
    assert result.metadata.filename == "trace.log"
    assert result.metadata.size_bytes == len(content.encode("utf-8"))
    assert result.metadata.encoding == "utf-8"
    assert result.content == content
    assert result.lines == ("first\r\n", "second\n", "\n", "last")


def test_ingests_txt_path_case_insensitively(tmp_path: Path) -> None:
    path = tmp_path / "trace.TXT"
    path.write_text("text log", encoding="utf-8")

    result = ingest_log(path)

    assert result.metadata.filename == "trace.TXT"
    assert result.content == "text log"


def test_rejects_unsupported_extension_before_reading(tmp_path: Path) -> None:
    path = tmp_path / "trace.csv"
    path.write_text("not a supported log", encoding="utf-8")

    with pytest.raises(UnsupportedLogTypeError, match="Unsupported log type"):
        ingest_log(path)


def test_rejects_unsupported_file_like_extension_without_reading() -> None:
    class ShouldNotRead(io.BytesIO):
        name = "trace.csv"

        def read(self, size: int = -1) -> bytes:
            raise AssertionError("content should not be read")

    with pytest.raises(UnsupportedLogTypeError):
        ingest_log(ShouldNotRead())


def test_missing_path_has_typed_error(tmp_path: Path) -> None:
    with pytest.raises(MissingLogFileError, match="not found"):
        ingest_log(tmp_path / "missing.log")


def test_directory_with_log_extension_is_unreadable(tmp_path: Path) -> None:
    directory = tmp_path / "directory.log"
    directory.mkdir()

    with pytest.raises(UnreadableLogError, match="Could not read log file"):
        ingest_log(directory)


def test_empty_file_is_valid(tmp_path: Path) -> None:
    path = tmp_path / "empty.log"
    path.write_bytes(b"")

    result = ingest_log(path)

    assert result.content == ""
    assert result.lines == ()
    assert result.metadata.size_bytes == 0
    assert result.metadata.encoding == "utf-8"


def test_utf8_bom_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "utf8.log"
    path.write_bytes(b"\xef\xbb\xbfhello")

    result = ingest_log(path)

    assert result.content == "hello"
    assert result.metadata.encoding == "utf-8-sig"


@pytest.mark.parametrize(
    ("raw", "expected_encoding"),
    [
        (b"\xff\xfe\x00\x00h\x00\x00\x00", "utf-32"),
        (b"\xff\xfeh\x00", "utf-16"),
    ],
)
def test_bom_detection_checks_utf32_before_utf16(
    tmp_path: Path, raw: bytes, expected_encoding: str
) -> None:
    path = tmp_path / "bom.log"
    path.write_bytes(raw)

    result = ingest_log(path)

    assert result.content == "h"
    assert result.metadata.encoding == expected_encoding


def test_windows1252_is_used_after_strict_utf8_fails(tmp_path: Path) -> None:
    path = tmp_path / "legacy.log"
    path.write_bytes(b"caf\xe9")

    result = ingest_log(path)

    assert result.content == "café"
    assert result.metadata.encoding == "cp1252"


def test_explicit_encoding_takes_precedence(tmp_path: Path) -> None:
    path = tmp_path / "explicit.log"
    path.write_bytes("café".encode("latin-1"))

    result = ingest_log(path, encoding="latin-1")

    assert result.content == "café"
    assert result.metadata.encoding == "iso8859-1"


def test_invalid_encoding_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "invalid.log"
    path.write_bytes(b"content")

    with pytest.raises(LogEncodingError, match="Unknown log encoding"):
        ingest_log(path, encoding="not-a-real-encoding")


def test_decoding_failure_has_typed_error(tmp_path: Path) -> None:
    path = tmp_path / "invalid.log"
    path.write_bytes(b"\x81")

    with pytest.raises(LogEncodingError, match="could not be decoded"):
        ingest_log(path)


def test_binary_file_like_input_restores_cursor_and_reports_exact_size() -> None:
    source = io.BytesIO(b"first\nsecond")
    source.name = "upload.log"  # type: ignore[attr-defined]
    source.seek(3)

    result = ingest_log(source)

    assert result.content == "first\nsecond"
    assert result.lines == ("first\n", "second")
    assert result.metadata.size_bytes == len(b"first\nsecond")
    assert result.metadata.encoding == "utf-8"
    assert source.tell() == 3


def test_explicit_filename_overrides_file_like_name() -> None:
    source = io.BytesIO(b"uploaded")
    source.name = "wrong.csv"  # type: ignore[attr-defined]

    result = ingest_log(source, filename="actual.txt")

    assert result.metadata.filename == "actual.txt"


def test_text_file_like_input_uses_text_without_estimating_size() -> None:
    source = io.StringIO("first\nsecond")
    source.name = "upload.txt"  # type: ignore[attr-defined]

    result = ingest_log(source)

    assert result.content == "first\nsecond"
    assert result.metadata.encoding is None
    assert result.metadata.size_bytes is None


def test_file_like_input_without_name_accepts_explicit_filename() -> None:
    result = ingest_log(io.BytesIO(b"content"), filename="upload.log")

    assert result.metadata.filename == "upload.log"


def test_file_like_input_without_name_is_invalid() -> None:
    with pytest.raises(InvalidLogInputError, match="requires a filename"):
        ingest_log(io.BytesIO(b"content"))


def test_unexpected_file_like_read_type_is_invalid() -> None:
    class InvalidReader:
        name = "invalid.log"

        def read(self, size: int = -1) -> int:
            return 42

    with pytest.raises(InvalidLogInputError, match="must return bytes or str"):
        ingest_log(InvalidReader())


def test_non_seekable_file_like_reads_from_current_position() -> None:
    class NonSeekableReader:
        name = "stream.log"

        def __init__(self) -> None:
            self._read = False

        def read(self, size: int = -1) -> bytes:
            if self._read:
                return b""
            self._read = True
            return b"remaining"

        def seekable(self) -> bool:
            return False

    result = ingest_log(NonSeekableReader())

    assert result.content == "remaining"


def test_read_failure_is_chained_and_cursor_is_restored() -> None:
    class FailingReader(io.BytesIO):
        name = "failing.log"

        def read(self, size: int = -1) -> bytes:
            raise OSError("simulated read failure")

    source = FailingReader(b"content")
    source.seek(2)

    with pytest.raises(UnreadableLogError) as error:
        ingest_log(source)

    assert isinstance(error.value.__cause__, OSError)
    assert source.tell() == 2
