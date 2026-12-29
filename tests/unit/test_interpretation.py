import io

from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    ApexDetails,
    DiagnosticSeverity,
    DomainTimestamp,
    EventCategory,
    InterpretedTrace,
    RecordDisposition,
    SourceIdentity,
)
from salesforce_automation_trace_analyzer.parsing import parse_log


def _interpret(content: str, source_id: str = "source-a") -> InterpretedTrace:
    log = ingest_log(io.BytesIO(content.encode()), filename=f"{source_id}.log")
    return interpret_trace(
        parse_log(log), source=SourceIdentity(source_id, log.metadata.filename)
    )


def test_every_parser_record_produces_exactly_one_interpretation_entry() -> None:
    content = (
        "header\n"
        "17:38:31.0|EXECUTION_STARTED\n"
        "17:38:31.1|FUTURE_EVENT|opaque\n"
        "not-a-timestamp|USER_DEBUG|message\n"
        "\n"
    )
    interpreted = _interpret(content)

    assert len(interpreted.records) == 5
    assert [record.disposition for record in interpreted.records] == [
        RecordDisposition.UNSTRUCTURED,
        RecordDisposition.INTERPRETED_EVENT,
        RecordDisposition.UNKNOWN_EVENT,
        RecordDisposition.MALFORMED,
        RecordDisposition.UNSTRUCTURED,
    ]
    assert len(interpreted.uninterpreted_records) == 4


def test_interpretation_converts_timestamp_and_keeps_domain_models_parser_free() -> None:
    interpreted = _interpret("17:38:31.0 (123)|METHOD_ENTRY|[5]|01p|run()\n")
    event = interpreted.events[0]

    assert event.category is EventCategory.METHOD
    assert isinstance(event.timestamp, DomainTimestamp)
    assert event.timestamp.elapsed_nanoseconds == 123
    assert isinstance(event.details, ApexDetails)
    assert event.details.source_line == 5


def test_missing_payload_is_retained_as_incomplete_event_with_issue() -> None:
    interpreted = _interpret("17:38:31.0|METHOD_ENTRY\n")
    record = interpreted.records[0]

    assert record.disposition is RecordDisposition.INCOMPLETE_EVENT
    assert record.event is not None
    assert record.issues[0].code == "MISSING_PAYLOAD"


def test_malformed_timestamp_stays_accountable_without_domain_event() -> None:
    interpreted = _interpret("99:99:99.0|USER_DEBUG|message\n")

    assert interpreted.records[0].disposition is RecordDisposition.MALFORMED
    assert interpreted.records[0].evidence.source_line_start == 1
    assert interpreted.issues[0].code == "MALFORMED_PARSER_RECORD"


def test_parser_diagnostics_are_preserved_in_order_with_source_spans() -> None:
    interpreted = _interpret(
        "17:38:31.0|CUSTOM_EVENT|opaque\n"
        "99:99:99.0|USER_DEBUG|bad clock\n"
        "17:38:31.1||missing identifier\n",
        "diagnostics",
    )

    assert [(item.code, item.message) for item in interpreted.diagnostics] == [
        (
            "UNKNOWN_EVENT_TYPE",
            "Event type 'CUSTOM_EVENT' is not in the initial event registry.",
        ),
        ("INVALID_TIMESTAMP", "Invalid timestamp value: hour must be in 0..23."),
        (
            "MISSING_EVENT_IDENTIFIER",
            "The event identifier is missing after the timestamp.",
        ),
    ]
    assert all(item.severity is DiagnosticSeverity.WARNING for item in interpreted.diagnostics)
    assert [
        (item.evidence.source_id, item.evidence.source_line_start, item.evidence.source_line_end)
        for item in interpreted.diagnostics
    ] == [
        ("diagnostics", 1, 1),
        ("diagnostics", 2, 2),
        ("diagnostics", 3, 3),
    ]
    assert interpreted.records[0].issues == ()
    assert interpreted.records[1].issues[0].code == "MALFORMED_PARSER_RECORD"
    assert interpreted.records[2].issues[0].code == "MALFORMED_PARSER_RECORD"
