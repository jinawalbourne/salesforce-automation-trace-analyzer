from __future__ import annotations

import io
from datetime import time
from pathlib import Path

from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.parsing import (
    DiagnosticSeverity,
    EventCategory,
    ParsedTrace,
    RecordClassification,
    parse_log,
)


FIXTURE_DIR = Path(__file__).parents[1] / "fixtures" / "salesforce"


def _parse_fixture(filename: str) -> ParsedTrace:
    log = ingest_log(FIXTURE_DIR / filename)
    return parse_log(log)


def test_empty_input_produces_no_records_or_diagnostics() -> None:
    log = ingest_log(io.BytesIO(b""), filename="empty.log")

    parsed = parse_log(log)

    assert parsed.records == ()
    assert parsed.diagnostics == ()
    assert "".join(record.raw_text for record in parsed.records) == log.content


def test_crlf_line_endings_are_preserved_and_reconstruct_exactly() -> None:
    content = (
        "17:38:30.0 (1000)|EXECUTION_STARTED\r\n"
        "header text\r\n"
        "\r\n"
        "final line"
    )
    log = ingest_log(
        io.BytesIO(content.encode("utf-8")), filename="crlf.log"
    )

    parsed = parse_log(log)

    assert [record.raw_text for record in parsed.records] == [
        "17:38:30.0 (1000)|EXECUTION_STARTED\r\n",
        "header text\r\n",
        "\r\n",
        "final line",
    ]
    assert "".join(record.raw_text for record in parsed.records) == content


def test_final_line_without_newline_is_preserved() -> None:
    content = "17:38:30.0|EXECUTION_FINISHED\nfinal line without newline"
    log = ingest_log(
        io.BytesIO(content.encode("utf-8")), filename="final-line.log"
    )

    parsed = parse_log(log)

    assert parsed.records[-1].raw_text == "final line without newline"
    assert parsed.records[-1].source_line_start == 2
    assert "".join(record.raw_text for record in parsed.records) == content


def test_multiple_consecutive_blank_lines_remain_separate_records() -> None:
    content = "before\n\n\n\nafter"
    log = ingest_log(
        io.BytesIO(content.encode("utf-8")), filename="blank-lines.log"
    )

    parsed = parse_log(log)

    assert [record.raw_text for record in parsed.records] == [
        "before\n",
        "\n",
        "\n",
        "\n",
        "after",
    ]
    assert [record.source_line_start for record in parsed.records] == [1, 2, 3, 4, 5]
    assert all(
        record.classification is RecordClassification.UNSTRUCTURED
        for record in parsed.records
    )
    assert "".join(record.raw_text for record in parsed.records) == content


def test_parsed_trace_retains_the_original_ingested_log_object() -> None:
    log = ingest_log(FIXTURE_DIR / "basic_events.log")

    parsed = parse_log(log)

    assert parsed.source is log


def test_malformed_timestamp_unknown_event_retains_identifier_and_payload() -> None:
    content = "99:99:99.000 (123)|FUTURE_EVENT|payload|with|pipes\n"
    log = ingest_log(
        io.BytesIO(content.encode("utf-8")), filename="unknown-malformed.log"
    )

    parsed = parse_log(log)
    record = parsed.records[0]

    assert record.classification is RecordClassification.MALFORMED
    assert record.event_type == "FUTURE_EVENT"
    assert record.payload == "payload|with|pipes"
    assert record.raw_text == content
    assert parsed.diagnostics[0].code == "INVALID_TIMESTAMP"
    assert "".join(item.raw_text for item in parsed.records) == log.content


def test_recognizes_execution_code_unit_and_method_events() -> None:
    parsed = _parse_fixture("basic_events.log")

    assert [record.event_type for record in parsed.records] == [
        "EXECUTION_STARTED",
        "CODE_UNIT_STARTED",
        "METHOD_ENTRY",
        "SYSTEM_METHOD_ENTRY",
        "SYSTEM_METHOD_EXIT",
        "METHOD_EXIT",
        "CODE_UNIT_FINISHED",
        "EXECUTION_FINISHED",
    ]
    assert all(
        record.classification is RecordClassification.RECOGNIZED
        for record in parsed.records
    )
    assert parsed.records[0].category is EventCategory.EXECUTION
    assert parsed.records[1].category is EventCategory.CODE_UNIT
    assert parsed.records[2].category is EventCategory.METHOD


def test_extracts_timestamps_with_and_without_elapsed_nanoseconds() -> None:
    parsed = _parse_fixture("basic_events.log")

    first = parsed.records[0].timestamp
    last = parsed.records[-1].timestamp
    assert first is not None
    assert first.raw_text == "17:38:31.0 (1017687)"
    assert first.local_time == time(17, 38, 31)
    assert first.elapsed_nanoseconds == 1_017_687
    assert last is not None
    assert last.raw_text == "17:38:31.6"
    assert last.local_time == time(17, 38, 31, 600_000)
    assert last.elapsed_nanoseconds is None


def test_recognizes_flow_database_and_governor_limit_categories() -> None:
    parsed = _parse_fixture("flow_database_and_limits.log")

    categories = {record.category for record in parsed.records}
    assert EventCategory.FLOW in categories
    assert EventCategory.DATABASE in categories
    assert EventCategory.GOVERNOR_LIMIT in categories
    assert all(
        record.classification is RecordClassification.RECOGNIZED
        for record in parsed.records
    )


def test_recognizes_exceptions_context_and_platform_event_boundaries() -> None:
    parsed = _parse_fixture("exceptions_and_context.log")

    categories = {record.category for record in parsed.records}
    assert EventCategory.EXCEPTION in categories
    assert EventCategory.CONTEXT in categories
    assert EventCategory.PLATFORM_EVENT in categories
    assert all(
        record.classification is RecordClassification.RECOGNIZED
        for record in parsed.records
    )


def test_recognizes_milestone_7_synchronous_event_additions() -> None:
    parsed = _parse_fixture("synchronous_automation_details.log")

    assert [record.event_type for record in parsed.records] == [
        "EXECUTION_STARTED",
        "CODE_UNIT_STARTED",
        "METHOD_ENTRY",
        "CONSTRUCTOR_ENTRY",
        "CONSTRUCTOR_EXIT",
        "FLOW_CREATE_INTERVIEW_BEGIN",
        "FLOW_CREATE_INTERVIEW_END",
        "FLOW_START_INTERVIEW_BEGIN",
        "FLOW_ELEMENT_BEGIN",
        "SOQL_EXECUTE_BEGIN",
        "SOQL_EXECUTE_END",
        "SOSL_EXECUTE_BEGIN",
        "SOSL_EXECUTE_END",
        "DML_BEGIN",
        "DML_END",
        "FLOW_ELEMENT_FAULT",
        "EXCEPTION_THROWN",
        "FLOW_START_INTERVIEW_END",
        "METHOD_EXIT",
        "CODE_UNIT_FINISHED",
        "EXECUTION_FINISHED",
    ]
    assert all(
        record.classification is RecordClassification.RECOGNIZED
        for record in parsed.records
    )
    assert "".join(record.raw_text for record in parsed.records) == parsed.source.content


def test_preserves_pipe_characters_in_raw_payload() -> None:
    parsed = _parse_fixture("exceptions_and_context.log")

    user_debug = parsed.records[1]
    assert user_debug.event_type == "USER_DEBUG"
    assert user_debug.payload == "[20]|DEBUG|message with | pipe characters"
    assert user_debug.raw_text.endswith("message with | pipe characters\n")


def test_unknown_events_are_retained_with_warning_diagnostic() -> None:
    parsed = _parse_fixture("unknown_malformed_and_unstructured.log")

    unknown = parsed.records[2]
    assert unknown.classification is RecordClassification.UNKNOWN_EVENT
    assert unknown.event_type == "CUSTOM_EVENT"
    assert unknown.payload == "future payload"
    assert any(
        diagnostic.code == "UNKNOWN_EVENT_TYPE"
        and diagnostic.severity is DiagnosticSeverity.WARNING
        for diagnostic in parsed.diagnostics
    )


def test_malformed_timestamp_retains_event_identifier_and_partial_timestamp() -> None:
    parsed = _parse_fixture("unknown_malformed_and_unstructured.log")

    malformed = parsed.records[3]
    assert malformed.classification is RecordClassification.MALFORMED
    assert malformed.event_type == "USER_DEBUG"
    assert malformed.timestamp is not None
    assert malformed.timestamp.raw_text == "99:99:99.000 (4011000)"
    assert malformed.timestamp.local_time is None
    assert malformed.timestamp.elapsed_nanoseconds == 4_011_000
    assert any(
        diagnostic.code == "INVALID_TIMESTAMP"
        and diagnostic.source_line_start == malformed.source_line_start
        for diagnostic in parsed.diagnostics
    )


def test_missing_event_identifier_is_malformed_without_losing_payload() -> None:
    parsed = _parse_fixture("unknown_malformed_and_unstructured.log")

    malformed = parsed.records[4]
    assert malformed.classification is RecordClassification.MALFORMED
    assert malformed.event_type is None
    assert malformed.payload == "payload without an event identifier"
    assert any(
        diagnostic.code == "MISSING_EVENT_IDENTIFIER"
        and diagnostic.source_line_start == malformed.source_line_start
        for diagnostic in parsed.diagnostics
    )


def test_missing_separator_is_malformed() -> None:
    parsed = _parse_fixture("unknown_malformed_and_unstructured.log")

    malformed = parsed.records[5]
    assert malformed.classification is RecordClassification.MALFORMED
    assert malformed.event_type is None
    assert any(
        diagnostic.code == "MISSING_EVENT_SEPARATOR"
        and diagnostic.source_line_start == malformed.source_line_start
        for diagnostic in parsed.diagnostics
    )


def test_invalid_timestamp_structure_keeps_recognizable_event_identifier() -> None:
    parsed = _parse_fixture("unknown_malformed_and_unstructured.log")

    malformed = parsed.records[6]
    assert malformed.classification is RecordClassification.MALFORMED
    assert malformed.event_type == "USER_DEBUG"
    assert malformed.payload == "[20]|DEBUG|missing timestamp structure"
    assert any(
        diagnostic.code == "INVALID_TIMESTAMP"
        and diagnostic.source_line_start == malformed.source_line_start
        for diagnostic in parsed.diagnostics
    )


def test_headers_and_blank_lines_are_unstructured_without_diagnostics() -> None:
    parsed = _parse_fixture("unknown_malformed_and_unstructured.log")

    assert parsed.records[0].classification is RecordClassification.UNSTRUCTURED
    assert parsed.records[1].classification is RecordClassification.UNSTRUCTURED
    assert parsed.records[7].classification is RecordClassification.UNSTRUCTURED
    diagnostic_lines = {
        diagnostic.source_line_start for diagnostic in parsed.diagnostics
    }
    assert 1 not in diagnostic_lines
    assert 2 not in diagnostic_lines
    assert 8 not in diagnostic_lines


def test_multiline_content_is_not_speculatively_grouped_or_discarded() -> None:
    parsed = _parse_fixture("multiline_content.log")

    assert len(parsed.records) == 4
    assert parsed.records[0].event_type == "FATAL_ERROR"
    assert parsed.records[1].classification is RecordClassification.UNSTRUCTURED
    assert parsed.records[2].classification is RecordClassification.UNSTRUCTURED
    assert parsed.records[1].source_line_start == 2
    assert parsed.records[2].source_line_start == 3
    assert parsed.records[1].raw_text == "stack trace line one\n"
    assert parsed.records[2].raw_text == "stack trace line two\n"


def test_every_record_has_exact_source_location_and_lossless_reconstruction() -> None:
    for fixture in FIXTURE_DIR.glob("*.log"):
        log = ingest_log(fixture)
        parsed = parse_log(log)

        assert "".join(record.raw_text for record in parsed.records) == log.content
        assert [
            record.source_line_start for record in parsed.records
        ] == list(range(1, len(parsed.records) + 1))
        assert all(
            record.source_line_start == record.source_line_end
            for record in parsed.records
        )


def test_limit_measurement_lines_remain_unstructured_parser_records() -> None:
    lines = [
        "10:00:00.1|LIMIT_USAGE_FOR_NS|(default)|\n",
        "  Number of SOQL queries: 9 out of 10\n",
        "\tNumber of DML statements: 1 out of 150 ******* CLOSE TO LIMIT\n",
    ]
    log = ingest_log(io.BytesIO("".join(lines).encode()), filename="limits.log")

    parsed = parse_log(log)

    assert [record.raw_text for record in parsed.records] == lines
    assert [record.source_line_start for record in parsed.records] == [1, 2, 3]
    assert parsed.records[0].classification is RecordClassification.RECOGNIZED
    for record in parsed.records[1:]:
        assert record.classification is RecordClassification.UNSTRUCTURED
        assert record.event_type is None
        assert record.category is None
        assert record.payload is None
    assert parsed.diagnostics == ()
