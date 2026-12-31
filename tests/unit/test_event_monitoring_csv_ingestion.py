from __future__ import annotations

import codecs
import io
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.event_monitoring_csv_ingestion import (
    CsvEncodingError,
    CsvIngestionError,
    InvalidCsvInputError,
    MissingCsvFileError,
    UnreadableCsvError,
    UnsupportedCsvTypeError,
    ingest_csv,
)
from salesforce_automation_trace_analyzer.models.event_monitoring_csv import (
    IngestedCsv,
)


def _named_bytes(data: bytes, name: str = "upload.csv") -> io.BytesIO:
    source = io.BytesIO(data)
    source.name = name  # type: ignore[attr-defined]
    return source


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_ingests_path_and_preserves_newlines(tmp_path: Path, newline: str) -> None:
    content = newline.join(["id,name", '1,"two', 'lines"', ""])
    path = tmp_path / "data.csv"
    path.write_bytes(content.encode("utf-8"))

    result = ingest_csv(str(path))

    assert isinstance(result, IngestedCsv)
    assert result.filename == "data.csv"
    assert result.content == content
    assert result.size_bytes == len(content.encode("utf-8"))
    assert result.encoding == "utf-8"


def test_extension_is_case_insensitive(tmp_path: Path) -> None:
    path = tmp_path / "data.CSV"
    path.write_bytes(b"id\n")

    assert ingest_csv(path).filename == "data.CSV"


def test_empty_file_is_ingested(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")

    result = ingest_csv(path)

    assert result.content == ""
    assert result.size_bytes == 0


def test_ingested_csv_is_immutable() -> None:
    result = ingest_csv(_named_bytes(b"id\n"))

    with pytest.raises(FrozenInstanceError):
        result.content = "changed"  # type: ignore[misc]


@pytest.mark.parametrize("encoding", [None, "utf-8", "UTF8", "utf-8-sig"])
def test_utf8_bom_is_removed_from_content(encoding: str | None) -> None:
    data = codecs.BOM_UTF8 + b"id,name\n"

    result = ingest_csv(_named_bytes(data), encoding=encoding)

    assert result.content == "id,name\n"
    assert result.encoding == "utf-8-sig"
    assert result.size_bytes == len(data)


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le"])
def test_explicit_encoding_decodes_and_drops_byte_order_mark(encoding: str) -> None:
    data = codecs.BOM_UTF16_LE + "id,café\n".encode("utf-16-le")

    result = ingest_csv(_named_bytes(data), encoding=encoding)

    assert result.content == "id,café\n"
    assert result.encoding == encoding


@pytest.mark.parametrize(
    "data",
    [b"id\ncaf\xe9\n", codecs.BOM_UTF8 + b"\xff", codecs.BOM_UTF16_LE + b"i\x00"],
)
def test_non_utf8_bytes_are_rejected_without_replacement(data: bytes) -> None:
    with pytest.raises(CsvEncodingError, match="could not be decoded"):
        ingest_csv(_named_bytes(data))


def test_explicit_single_byte_encoding_is_supported() -> None:
    result = ingest_csv(_named_bytes(b"caf\xe9\n"), encoding="cp1252")

    assert result.content == "café\n"
    assert result.encoding == "cp1252"


def test_explicit_encoding_is_strict() -> None:
    with pytest.raises(CsvEncodingError, match="could not be decoded"):
        ingest_csv(_named_bytes(b"caf\xc3\xa9\n"), encoding="ascii")


@pytest.mark.parametrize(
    ("encoding", "message"),
    [("not-a-codec", "Unknown CSV encoding"), ("base64", "Not a text encoding")],
)
def test_unusable_encoding_names_are_rejected(encoding: str, message: str) -> None:
    with pytest.raises(CsvEncodingError, match=message):
        ingest_csv(_named_bytes(b"id\n"), encoding=encoding)


@pytest.mark.parametrize("data", [b"id,name\r\n1,a\r\n", "id,name\r\n1,a\r\n"])
def test_seekable_stream_is_read_fully_and_cursor_restored(data: bytes | str) -> None:
    source = io.BytesIO(data) if isinstance(data, bytes) else io.StringIO(data, newline="")
    source.seek(4)

    result = ingest_csv(source, filename="stream.csv")

    assert result.content == "id,name\r\n1,a\r\n"
    assert source.tell() == 4


def test_text_stream_reports_unknown_size_and_drops_byte_order_mark() -> None:
    result = ingest_csv(io.StringIO("\ufeffid\n"), filename="text.csv")

    assert result.content == "id\n"
    assert result.size_bytes is None
    assert result.encoding is None


def test_text_file_object_preserves_newlines_and_declared_encoding(
    tmp_path: Path,
) -> None:
    path = tmp_path / "opened.csv"
    path.write_bytes(b"id\r\n1\r\n")

    with path.open(encoding="utf-8", newline="") as handle:
        result = ingest_csv(handle)

    assert result.filename == "opened.csv"
    assert result.content == "id\r\n1\r\n"
    assert result.encoding == "utf-8"
    assert result.size_bytes is None


def test_text_stream_decoding_failure_is_an_encoding_error() -> None:
    source = io.TextIOWrapper(io.BytesIO(b"caf\xe9\n"), encoding="utf-8")

    with pytest.raises(CsvEncodingError) as error:
        ingest_csv(source, filename="text.csv")

    assert isinstance(error.value.__cause__, UnicodeDecodeError)


def test_upload_object_uses_its_name_without_directories() -> None:
    class UploadedFile(io.BytesIO):
        name = "folder/export.csv"

    assert ingest_csv(UploadedFile(b"id\n")).filename == "export.csv"


def test_explicit_filename_takes_precedence_over_name() -> None:
    source = _named_bytes(b"id\n", name="wrong.txt")

    result = ingest_csv(source, filename=Path("folder") / "actual.csv")

    assert result.filename == "actual.csv"


@pytest.mark.parametrize("name", ["data.txt", "data.log", "data", "data.csv.gz"])
def test_unsupported_extension_is_rejected_before_reading(name: str) -> None:
    class ShouldNotRead(io.BytesIO):
        def read(self, size: int = -1) -> bytes:
            raise AssertionError("content should not be read")

    with pytest.raises(UnsupportedCsvTypeError):
        ingest_csv(ShouldNotRead(), filename=name)


def test_file_like_without_name_is_invalid() -> None:
    with pytest.raises(InvalidCsvInputError, match="requires a filename"):
        ingest_csv(io.BytesIO(b"id\n"))


@pytest.mark.parametrize("name", ["", "   ", 3])
def test_unusable_file_like_name_is_invalid(name: object) -> None:
    source = io.BytesIO(b"id\n")
    source.name = name  # type: ignore[attr-defined]

    with pytest.raises(InvalidCsvInputError, match="non-empty filename"):
        ingest_csv(source)


def test_input_without_read_method_is_invalid() -> None:
    with pytest.raises(InvalidCsvInputError, match="callable .read"):
        ingest_csv(object(), filename="data.csv")  # type: ignore[arg-type]


def test_unexpected_read_type_is_invalid() -> None:
    class InvalidReader:
        def read(self, size: int = -1) -> int:
            return 42

    with pytest.raises(InvalidCsvInputError, match="must return bytes or str"):
        ingest_csv(InvalidReader(), filename="data.csv")  # type: ignore[arg-type]


def test_non_seekable_input_is_read_from_current_position() -> None:
    class NonSeekableReader:
        name = "stream.csv"

        def read(self, size: int = -1) -> bytes:
            return b"remaining\n"

        def seekable(self) -> bool:
            return False

    assert ingest_csv(NonSeekableReader()).content == "remaining\n"


def test_read_failure_is_chained_and_cursor_restored() -> None:
    class FailingReader(io.BytesIO):
        def read(self, size: int = -1) -> bytes:
            raise OSError("simulated read failure")

    source = FailingReader(b"content")
    source.seek(2)

    with pytest.raises(UnreadableCsvError) as error:
        ingest_csv(source, filename="failing.csv")

    assert isinstance(error.value.__cause__, OSError)
    assert source.tell() == 2


def test_missing_path_has_typed_error(tmp_path: Path) -> None:
    with pytest.raises(MissingCsvFileError, match="not found") as error:
        ingest_csv(tmp_path / "missing.csv")

    assert isinstance(error.value, CsvIngestionError)


def test_directory_path_is_unreadable(tmp_path: Path) -> None:
    directory = tmp_path / "directory.csv"
    directory.mkdir()

    with pytest.raises(UnreadableCsvError, match="Could not read CSV file"):
        ingest_csv(directory)


@pytest.mark.parametrize("consumed_lines", [1, 2])
def test_partially_iterated_text_file_is_rejected_without_moving_it(
    tmp_path: Path, consumed_lines: int
) -> None:
    path = tmp_path / "iterated.csv"
    path.write_bytes(b"id\n1\n2\n3\n")

    with path.open(encoding="utf-8", newline="") as handle:
        for _ in range(consumed_lines):
            next(handle)

        with pytest.raises(UnreadableCsvError, match="rewind") as error:
            ingest_csv(handle)

        assert isinstance(error.value.__cause__, OSError)
        assert handle.read() == "".join(["id\n", "1\n", "2\n", "3\n"][consumed_lines:])


@pytest.mark.parametrize("failing_method", ["tell", "seek"])
def test_seekable_stream_that_cannot_be_rewound_is_not_read(
    failing_method: str,
) -> None:
    class BrokenStream(io.BytesIO):
        was_read = False

        def read(self, size: int = -1) -> bytes:
            self.was_read = True
            return super().read(size)

    def fail(*args: object) -> int:
        raise OSError(f"simulated {failing_method} failure")

    source = BrokenStream(b"id\n1\n")
    source.seek(3)
    setattr(source, failing_method, fail)

    with pytest.raises(UnreadableCsvError, match="rewind"):
        ingest_csv(source, filename="broken.csv")

    assert not source.was_read
    assert io.BytesIO.tell(source) == 3


@pytest.mark.parametrize("data", [b"id,name\n1,a\n", "id,name\n1,a\n"])
def test_cursor_at_position_zero_is_restored(data: bytes | str) -> None:
    source = io.BytesIO(data) if isinstance(data, bytes) else io.StringIO(data)

    result = ingest_csv(source, filename="stream.csv")

    assert result.content == "id,name\n1,a\n"
    assert source.tell() == 0
    assert source.read() == data


class _RestoreFails(io.BytesIO):
    """Rewinds once, then refuses to return to the original position."""

    seek_calls = 0

    def seek(self, position: int, whence: int = 0) -> int:
        self.seek_calls += 1
        if self.seek_calls > 1:
            raise OSError("simulated restore failure")
        return super().seek(position, whence)


@pytest.mark.parametrize("position", [0, 3])
def test_failure_to_restore_the_cursor_is_reported(position: int) -> None:
    source = _RestoreFails(b"id\n1\n")
    source.read(position)

    with pytest.raises(UnreadableCsvError, match="original position") as error:
        ingest_csv(source, filename="stream.csv")

    assert isinstance(error.value.__cause__, OSError)


def test_read_error_is_kept_when_the_cursor_also_cannot_be_restored() -> None:
    class ReadAndRestoreFail(_RestoreFails):
        def read(self, size: int = -1) -> bytes:
            raise OSError("simulated read failure")

    with pytest.raises(UnreadableCsvError, match="Could not read") as error:
        ingest_csv(ReadAndRestoreFail(b"id\n"), filename="stream.csv")

    assert str(error.value.__cause__) == "simulated read failure"
    assert "simulated restore failure" in "".join(error.value.__notes__)


def test_requested_encoding_is_not_recorded_for_text_streams(
    tmp_path: Path,
) -> None:
    path = tmp_path / "declared.csv"
    path.write_bytes("é\n".encode("utf-8"))

    with path.open(encoding="utf-8", newline="") as handle:
        declared = ingest_csv(handle, encoding="latin-1")
    undeclared = ingest_csv(
        io.StringIO("é\n"), filename="memory.csv", encoding="ascii"
    )

    assert (declared.content, declared.encoding) == ("é\n", "utf-8")
    assert (undeclared.content, undeclared.encoding) == ("é\n", None)


def test_unknown_requested_encoding_is_still_rejected_for_text_streams() -> None:
    with pytest.raises(CsvEncodingError, match="Unknown CSV encoding"):
        ingest_csv(
            io.StringIO("id\n"), filename="text.csv", encoding="not-a-codec"
        )


def test_unrecognized_stream_encoding_is_not_recorded() -> None:
    class OddStream(io.StringIO):
        encoding = "not-a-codec"

    assert ingest_csv(OddStream("id\n"), filename="odd.csv").encoding is None
