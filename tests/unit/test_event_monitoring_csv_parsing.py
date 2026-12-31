from __future__ import annotations

import copy
import csv
import io
import pickle
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.event_monitoring_csv_ingestion import (
    ingest_csv,
)
from salesforce_automation_trace_analyzer.event_monitoring_csv_parsing import (
    CsvParsingError,
    CsvSchemaError,
    MalformedCsvError,
    parse_csv,
    record_text,
)
from salesforce_automation_trace_analyzer.models.event_monitoring_csv import (
    CsvColumnSpec,
    CsvDiagnosticCode,
    CsvDiagnosticSeverity,
    CsvEvidence,
    CsvFieldType,
    CsvSchemaManifest,
    ParsedCsv,
)


FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "csv"


def _parse(content: str, manifest: CsvSchemaManifest | None = None) -> ParsedCsv:
    ingested = ingest_csv(io.StringIO(content, newline=""), filename="data.csv")
    return parse_csv(ingested, source_id="csv-1", manifest=manifest)


def _parse_fixture(filename: str) -> ParsedCsv:
    return parse_csv(ingest_csv(FIXTURE_DIR / filename), source_id="csv-1")


def _manifest(*columns: CsvColumnSpec, **options: bool) -> CsvSchemaManifest:
    return CsvSchemaManifest(name="synthetic", columns=columns, **options)


def test_parses_header_records_and_evidence() -> None:
    parsed = _parse_fixture("basic.csv")

    assert parsed.source_id == "csv-1"
    assert parsed.header == ("id", "name", "count")
    assert parsed.header_evidence == CsvEvidence("csv-1", None, 1, 1)
    assert [record.fields for record in parsed.records] == [
        ("1", "alpha", "3"),
        ("2", "beta", "0"),
    ]
    assert [record.evidence for record in parsed.records] == [
        CsvEvidence("csv-1", 1, 2, 2),
        CsvEvidence("csv-1", 2, 3, 3),
    ]
    assert parsed.diagnostics == ()
    assert parsed.manifest is None


def test_quoted_commas_escaped_quotes_and_multiline_fields() -> None:
    parsed = _parse_fixture("quoted_multiline.csv")

    assert [record.fields for record in parsed.records] == [
        ("1", "alpha, first", 'said "hello"'),
        ("2", "beta", "line one\nline two\n\nline four"),
        ("3", "gamma", ""),
    ]
    assert [
        (
            record.evidence.record_number,
            record.evidence.source_line_start,
            record.evidence.source_line_end,
        )
        for record in parsed.records
    ] == [(1, 2, 2), (2, 3, 6), (3, 7, 7)]


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_record_text_reconstructs_content_exactly(newline: str) -> None:
    content = newline.join(['id,"long', 'name"', '1,"a', "", 'b"', "2,c"])

    parsed = _parse(content)

    assert parsed.header == ("id", f"long{newline}name")
    assert parsed.records[0].fields == ("1", f"a{newline}{newline}b")
    assert record_text(parsed, parsed.records[0].evidence) == (
        f'1,"a{newline}{newline}b"{newline}'
    )
    assert record_text(parsed, parsed.records[1].evidence) == "2,c"
    spans = [parsed.header_evidence] + [record.evidence for record in parsed.records]
    assert "".join(record_text(parsed, evidence) for evidence in spans) == content


@pytest.mark.parametrize("character", ["\x0b", "\x0c", "\x1c", "\x85", "\u2028"])
def test_only_cr_and_lf_end_physical_lines(character: str) -> None:
    parsed = _parse(f"id,note\n1,a{character}b\n2,c\n")

    assert parsed.records[0].fields == ("1", f"a{character}b")
    assert parsed.records[1].evidence.source_line_start == 3
    assert record_text(parsed, parsed.records[1].evidence) == "2,c\n"


def test_source_content_is_retained_once() -> None:
    ingested = ingest_csv(io.StringIO("id\n1\n"), filename="data.csv")

    parsed = parse_csv(ingested, source_id="csv-1")

    assert parsed.source is ingested
    assert not hasattr(parsed.records[0], "raw_text")
    assert parsed.line_offsets == (0, 3, 5)


def test_row_width_mismatches_are_retained_with_diagnostics() -> None:
    parsed = _parse_fixture("row_width_mismatch.csv")

    assert [record.fields for record in parsed.records] == [
        ("1", "alpha"),
        ("2", "beta", "0", "extra"),
        (),
        ("3", "gamma", "7"),
    ]
    assert [record.evidence.record_number for record in parsed.records] == [1, 2, 3, 4]
    assert [item.evidence for item in parsed.diagnostics] == [
        record.evidence for record in parsed.records[:3]
    ]
    assert {item.code for item in parsed.diagnostics} == {
        CsvDiagnosticCode.ROW_WIDTH_MISMATCH
    }
    assert {item.severity for item in parsed.diagnostics} == {
        CsvDiagnosticSeverity.WARNING
    }
    assert parsed.diagnostics[0].message == (
        "Record 1 has 2 fields; the header has 3."
    )


def test_header_only_content_has_no_records() -> None:
    parsed = _parse("id,name\n")

    assert parsed.header == ("id", "name")
    assert parsed.records == ()


def test_field_values_are_not_trimmed_or_converted() -> None:
    manifest = _manifest(
        CsvColumnSpec("id", field_type=CsvFieldType.INTEGER),
        CsvColumnSpec("when", field_type=CsvFieldType.DATETIME),
    )

    parsed = _parse('id,when\n not-a-number , "x"\n', manifest)

    assert parsed.records[0].fields == (" not-a-number ", ' "x"')
    assert parsed.manifest is manifest


@pytest.mark.parametrize("content", ["", "\n", "\nid,name\n"])
def test_missing_header_is_rejected(content: str) -> None:
    with pytest.raises(CsvSchemaError) as error:
        _parse(content)

    assert error.value.diagnostic.code is CsvDiagnosticCode.MISSING_HEADER
    assert error.value.diagnostic.evidence == (
        None if not content else CsvEvidence("csv-1", None, 1, 1)
    )


def test_duplicate_headers_are_rejected() -> None:
    with pytest.raises(CsvSchemaError) as error:
        _parse_fixture("duplicate_header.csv")

    diagnostic = error.value.diagnostic
    assert diagnostic.code is CsvDiagnosticCode.DUPLICATE_HEADER
    assert diagnostic.severity is CsvDiagnosticSeverity.ERROR
    assert diagnostic.column_name == "id"
    assert diagnostic.evidence == CsvEvidence("csv-1", None, 1, 1)


def test_header_names_differing_by_case_or_space_are_distinct() -> None:
    assert _parse("id,ID, id\n").header == ("id", "ID", " id")


def test_optional_columns_may_be_absent_and_extras_are_kept_by_default() -> None:
    manifest = _manifest(
        CsvColumnSpec("id"), CsvColumnSpec("comment", required=False)
    )

    parsed = _parse("extra,id\nx,1\n", manifest)

    assert parsed.header == ("extra", "id")
    assert parsed.records[0].fields == ("x", "1")


def test_every_missing_required_column_is_reported() -> None:
    manifest = _manifest(
        CsvColumnSpec("id"), CsvColumnSpec("name"), CsvColumnSpec("count")
    )

    with pytest.raises(CsvSchemaError) as error:
        _parse("ID,name\n", manifest)

    assert [(item.code, item.column_name) for item in error.value.diagnostics] == [
        (CsvDiagnosticCode.MISSING_REQUIRED_COLUMN, "id"),
        (CsvDiagnosticCode.MISSING_REQUIRED_COLUMN, "count"),
    ]


def test_additional_columns_can_be_disallowed() -> None:
    manifest = _manifest(CsvColumnSpec("id"), allow_additional_columns=False)

    with pytest.raises(CsvSchemaError) as error:
        _parse("id,extra\n", manifest)

    assert error.value.diagnostic.code is CsvDiagnosticCode.UNEXPECTED_COLUMN
    assert error.value.diagnostic.column_name == "extra"


def test_declared_order_is_not_enforced_by_default() -> None:
    manifest = _manifest(CsvColumnSpec("id"), CsvColumnSpec("name"))

    assert _parse("name,id\n", manifest).header == ("name", "id")


def test_declared_order_ignores_extras_and_absent_optional_columns() -> None:
    manifest = _manifest(
        CsvColumnSpec("id"),
        CsvColumnSpec("comment", required=False),
        CsvColumnSpec("name"),
        enforce_column_order=True,
    )

    parsed = _parse("first,id,middle,name\n", manifest)

    assert parsed.header == ("first", "id", "middle", "name")


def test_declared_order_violation_is_rejected_when_requested() -> None:
    manifest = _manifest(
        CsvColumnSpec("id"), CsvColumnSpec("name"), enforce_column_order=True
    )

    with pytest.raises(CsvSchemaError) as error:
        _parse("name,id\n", manifest)

    assert error.value.diagnostic.code is CsvDiagnosticCode.COLUMN_ORDER_MISMATCH
    assert error.value.diagnostic.column_name == "name"


def test_manifest_and_column_declarations_are_validated() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        CsvColumnSpec("")
    with pytest.raises(ValueError, match="must not repeat"):
        _manifest(CsvColumnSpec("id"), CsvColumnSpec("id", required=False))


def test_unterminated_quote_raises_without_partial_results() -> None:
    with pytest.raises(MalformedCsvError) as error:
        _parse_fixture("unterminated_quote.csv")

    diagnostic = error.value.diagnostic
    assert isinstance(error.value, CsvParsingError)
    assert isinstance(error.value.__cause__, csv.Error)
    assert diagnostic.code is CsvDiagnosticCode.MALFORMED_CSV
    assert diagnostic.severity is CsvDiagnosticSeverity.ERROR
    assert diagnostic.evidence == CsvEvidence("csv-1", 2, 3, 4)


@pytest.mark.parametrize(
    ("content", "record_number", "line"),
    [
        ('"id"x,name\n', None, 1),
        ('id,name\n1,"secret"x\n2,b\n', 1, 2),
        ('id,name\n1,a\n2,"secret', 2, 3),
    ],
)
def test_malformed_quoting_locates_failure_without_echoing_values(
    content: str, record_number: int | None, line: int
) -> None:
    with pytest.raises(MalformedCsvError) as error:
        _parse(content)

    assert error.value.diagnostic.evidence == CsvEvidence(
        "csv-1", record_number, line, line
    )
    assert "secret" not in str(error.value)


def test_quote_inside_unquoted_field_is_literal_data() -> None:
    assert _parse('id\na"b\n').records[0].fields == ('a"b',)


def test_field_over_size_limit_has_its_own_diagnostic_code() -> None:
    value = "x" * (csv.field_size_limit() + 1)

    with pytest.raises(MalformedCsvError) as error:
        _parse(f"id\n{value}\n")

    assert (
        error.value.diagnostic.code is CsvDiagnosticCode.FIELD_SIZE_LIMIT_EXCEEDED
    )


def test_source_id_is_required() -> None:
    ingested = ingest_csv(io.StringIO("id\n"), filename="data.csv")

    with pytest.raises(ValueError, match="source ID"):
        parse_csv(ingested, source_id="")


@pytest.mark.parametrize(
    "evidence",
    [
        CsvEvidence("other", 1, 2, 2),
        CsvEvidence("csv-1", 1, 0, 1),
        CsvEvidence("csv-1", 1, 2, 1),
        CsvEvidence("csv-1", 1, 2, 3),
    ],
)
def test_record_text_rejects_unresolvable_evidence(evidence: CsvEvidence) -> None:
    parsed = _parse("id\n1\n")

    with pytest.raises(ValueError):
        record_text(parsed, evidence)


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ("", CsvDiagnosticCode.MISSING_HEADER),
        ("\n", CsvDiagnosticCode.MISSING_HEADER),
        ("id,id\n", CsvDiagnosticCode.DUPLICATE_HEADER),
        ('id\n"open\n', CsvDiagnosticCode.MALFORMED_CSV),
    ],
)
def test_error_diagnostics_retain_source_identity(
    content: str, code: CsvDiagnosticCode
) -> None:
    with pytest.raises(CsvParsingError) as error:
        _parse(content)

    assert error.value.diagnostic.code is code
    assert error.value.diagnostic.source_id == "csv-1"


def test_warning_diagnostics_retain_source_identity() -> None:
    assert _parse("id,name\n1\n").diagnostics[0].source_id == "csv-1"


@pytest.mark.parametrize("container", [list, iter, tuple])
def test_manifest_columns_from_any_iterable_are_enforced(container) -> None:
    columns = [CsvColumnSpec("id"), CsvColumnSpec("name")]

    manifest = CsvSchemaManifest(name="synthetic", columns=container(columns))

    assert manifest.columns == tuple(columns)
    assert hash(manifest)
    with pytest.raises(CsvSchemaError) as error:
        _parse("id\n", manifest)
    assert error.value.diagnostic.column_name == "name"


def test_duplicate_columns_from_a_generator_are_rejected() -> None:
    with pytest.raises(ValueError, match="must not repeat"):
        CsvSchemaManifest(
            name="synthetic", columns=(CsvColumnSpec("id") for _ in range(2))
        )


@pytest.mark.parametrize(
    "clone",
    [copy.copy, copy.deepcopy, lambda error: pickle.loads(pickle.dumps(error))],
    ids=["copy", "deepcopy", "pickle"],
)
@pytest.mark.parametrize("content", ["a,a,b,b\n", 'id\n"open\n'])
def test_parsing_errors_keep_diagnostics_when_cloned(clone, content: str) -> None:
    with pytest.raises(CsvParsingError) as error:
        _parse(content)
    original = error.value

    cloned = clone(original)

    assert type(cloned) is type(original)
    assert cloned.diagnostics == original.diagnostics
    assert cloned.diagnostic == original.diagnostic
    assert str(cloned) == str(original)


@pytest.mark.parametrize(
    ("content", "manifest", "message"),
    [
        (
            "4111-secret,x,4111-secret\n",
            None,
            "Header columns 1 and 3 have the same name.",
        ),
        (
            "id,4111-secret\n",
            _manifest(CsvColumnSpec("id"), allow_additional_columns=False),
            "Header column 2 is not declared by the manifest.",
        ),
    ],
    ids=["duplicate", "unexpected"],
)
def test_header_values_are_not_echoed_in_error_messages(
    content: str, manifest: CsvSchemaManifest | None, message: str
) -> None:
    with pytest.raises(CsvSchemaError) as error:
        _parse(content, manifest)

    assert str(error.value) == message
    assert "secret" not in repr(error.value)
    assert error.value.diagnostic.column_name == "4111-secret"


def test_field_at_size_limit_is_accepted_and_global_limit_unchanged() -> None:
    limit = csv.field_size_limit()

    parsed = _parse(f"id\n{'x' * limit}\n")

    assert len(parsed.records[0].fields[0]) == limit
    assert csv.field_size_limit() == limit


def test_field_size_error_explains_the_limit_and_possible_cause() -> None:
    limit = csv.field_size_limit()

    with pytest.raises(MalformedCsvError) as error:
        _parse(f"id\n{'x' * (limit + 1)}\n")

    assert str(limit) in str(error.value)
    assert "unclosed quote" in str(error.value)
    assert error.value.diagnostic.evidence == CsvEvidence("csv-1", 1, 2, 2)
    assert csv.field_size_limit() == limit


def test_unclosed_quote_beyond_size_limit_is_reported_as_size_limit() -> None:
    content = 'id\n"open\n' + "filler\n" * (csv.field_size_limit() // 7 + 1)

    with pytest.raises(MalformedCsvError) as error:
        _parse(content)

    assert (
        error.value.diagnostic.code is CsvDiagnosticCode.FIELD_SIZE_LIMIT_EXCEEDED
    )
    assert "unclosed quote" in str(error.value)


def test_parser_honors_a_limit_set_by_the_caller() -> None:
    previous = csv.field_size_limit(4)
    try:
        assert _parse("id\nabcd\n").records[0].fields == ("abcd",)
        with pytest.raises(MalformedCsvError) as error:
            _parse("id\nabcde\n")
        assert (
            error.value.diagnostic.code
            is CsvDiagnosticCode.FIELD_SIZE_LIMIT_EXCEEDED
        )
        assert csv.field_size_limit() == 4
    finally:
        csv.field_size_limit(previous)


@pytest.mark.parametrize(
    ("header", "misplaced"),
    [("b,a,c", ["b"]), ("a,c,b", ["c"]), ("c,b,a", ["b", "c"])],
)
def test_declared_order_is_checked_across_all_columns(
    header: str, misplaced: list[str]
) -> None:
    manifest = _manifest(
        CsvColumnSpec("a"),
        CsvColumnSpec("b"),
        CsvColumnSpec("c"),
        enforce_column_order=True,
    )

    with pytest.raises(CsvSchemaError) as error:
        _parse(f"{header}\n", manifest)

    assert [item.column_name for item in error.value.diagnostics] == misplaced


def test_three_or_more_duplicate_headers_are_reported_once() -> None:
    with pytest.raises(CsvSchemaError) as error:
        _parse("x,y,x,x\n")

    assert len(error.value.diagnostics) == 1
    assert error.value.diagnostic.column_name == "x"
    assert str(error.value) == "Header columns 1, 3 and 4 have the same name."


def test_duplicate_headers_are_reported_instead_of_manifest_errors() -> None:
    manifest = _manifest(
        CsvColumnSpec("id"),
        CsvColumnSpec("name"),
        allow_additional_columns=False,
    )

    with pytest.raises(CsvSchemaError) as error:
        _parse("id,id,extra\n", manifest)

    assert [item.code for item in error.value.diagnostics] == [
        CsvDiagnosticCode.DUPLICATE_HEADER
    ]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "The CSV content is empty, so there is no header record."),
        (
            "\nid,name\n1,a\n",
            "The first line is blank; the header record must be on line 1.",
        ),
    ],
)
def test_missing_header_message_describes_what_was_found(
    content: str, message: str
) -> None:
    with pytest.raises(CsvSchemaError) as error:
        _parse(content)

    assert str(error.value) == message


@pytest.mark.parametrize("field_type", ["nonsense", None, 3])
def test_invalid_field_type_is_rejected(field_type: object) -> None:
    with pytest.raises(ValueError, match="field_type"):
        CsvColumnSpec("id", field_type=field_type)  # type: ignore[arg-type]


def test_field_type_value_is_normalized_to_the_enum() -> None:
    column = CsvColumnSpec("id", field_type="INTEGER")  # type: ignore[arg-type]

    assert column.field_type is CsvFieldType.INTEGER


@pytest.mark.parametrize("name", [None, 3])
def test_non_string_column_name_is_rejected(name: object) -> None:
    with pytest.raises(TypeError, match="column name must be a string"):
        CsvColumnSpec(name)  # type: ignore[arg-type]


@pytest.mark.parametrize("columns", [("id",), (None,), "id", None, 3])
def test_invalid_manifest_columns_are_rejected(columns: object) -> None:
    with pytest.raises(TypeError, match="CsvColumnSpec"):
        CsvSchemaManifest(name="synthetic", columns=columns)  # type: ignore[arg-type]
