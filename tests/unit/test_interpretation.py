import io
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.ingestion import ingest_log
from salesforce_automation_trace_analyzer.interpretation import interpret_trace
from salesforce_automation_trace_analyzer.models import (
    ApexDetails,
    DatabaseOperationDetails,
    DiagnosticSeverity,
    DomainTimestamp,
    EventCategory,
    FlowDetails,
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


@pytest.mark.parametrize(
    "event_type",
    [
        "CODE_UNIT_FINISHED",
        "FLOW_START_INTERVIEW_END",
        "FLOW_ELEMENT_END",
        "DML_END",
        "SOQL_EXECUTE_END",
        "SOSL_EXECUTE_END",
        "QUERY_MORE_END",
    ],
)
def test_payloadless_end_events_remain_complete(event_type: str) -> None:
    interpreted = _interpret(f"17:38:31.0|{event_type}\n", "payloadless")

    record = interpreted.records[0]
    assert record.disposition is RecordDisposition.INTERPRETED_EVENT
    assert all(issue.code != "MISSING_PAYLOAD" for issue in record.issues)


def test_existing_payload_validation_still_applies() -> None:
    interpreted = _interpret("17:38:31.0|FLOW_ELEMENT_BEGIN|interview||name\n")

    assert interpreted.records[0].disposition is RecordDisposition.INCOMPLETE_EVENT
    assert interpreted.records[0].issues[0].code == "INCOMPLETE_FLOW_PAYLOAD"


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


def test_interprets_synchronous_fixture_details_with_evidence() -> None:
    fixture = Path(__file__).parents[1] / "fixtures" / "salesforce" / "synchronous_automation_details.log"
    log = ingest_log(fixture)
    interpreted = interpret_trace(
        parse_log(log), source=SourceIdentity("sync", log.metadata.filename)
    )

    events = {
        record.event.event_type: record.event
        for record in interpreted.records
        if record.event is not None
    }

    code_unit = events["CODE_UNIT_STARTED"]
    assert isinstance(code_unit.details, ApexDetails)
    assert code_unit.details.code_unit == (
        "Account trigger on Account trigger event BeforeUpdate for [new]"
    )
    assert code_unit.details.type_ref == "__sfdc_trigger/AccountTrigger"
    assert code_unit.evidence.source_line_start == 2

    constructor = events["CONSTRUCTOR_ENTRY"]
    assert isinstance(constructor.details, ApexDetails)
    assert constructor.details.class_id == "01p000000000002"
    assert constructor.details.method == "<init>()"
    assert constructor.details.type_ref == "AccountHandler"
    assert constructor.details.source_line == 7

    create_begin = events["FLOW_CREATE_INTERVIEW_BEGIN"]
    assert isinstance(create_begin.details, FlowDetails)
    assert create_begin.details.organization_id == "00D000000000001"
    assert create_begin.details.definition_id == "300000000000001"
    assert create_begin.details.version_id == "301000000000001"

    element = events["FLOW_ELEMENT_BEGIN"]
    assert isinstance(element.details, FlowDetails)
    assert element.details.interview_id == "302000000000001"
    assert element.details.element_type == "Assignment"
    assert element.details.element_name == "Set Status"

    fault = events["FLOW_ELEMENT_FAULT"]
    assert isinstance(fault.details, FlowDetails)
    assert fault.details.message == "Account update failed"
    assert fault.details.element_type == "Assignment"
    assert fault.details.element_name == "Set Status"
    assert fault.evidence.source_id == "sync"
    assert fault.evidence.source_line_start == 16
    assert fault.evidence.source_line_end == 16

    query = events["SOQL_EXECUTE_BEGIN"]
    assert isinstance(query.details, DatabaseOperationDetails)
    assert query.details.query == "SELECT Id FROM Account"
    assert query.details.aggregations == 0

    query_end = events["SOQL_EXECUTE_END"]
    assert isinstance(query_end.details, DatabaseOperationDetails)
    assert query_end.details.rows == 1
    assert query_end.details.explicit_duration == 4

    sosl = events["SOSL_EXECUTE_BEGIN"]
    assert isinstance(sosl.details, DatabaseOperationDetails)
    assert sosl.details.query == "FIND 'Acme'"
    sosl_end = events["SOSL_EXECUTE_END"]
    assert isinstance(sosl_end.details, DatabaseOperationDetails)
    assert sosl_end.details.rows == 1
    assert sosl_end.details.explicit_duration == 3

    exception = events["EXCEPTION_THROWN"]
    assert exception.details.exception_type == "System.DmlException"
    assert exception.details.message == "Update failed for synthetic record"


def test_missing_flow_fields_remain_none_and_create_validation_issue() -> None:
    interpreted = _interpret(
        "17:38:31.0|FLOW_CREATE_INTERVIEW_BEGIN|org||version\n",
        "missing-flow-fields",
    )

    event = interpreted.events[0]
    assert isinstance(event.details, FlowDetails)
    assert event.details.organization_id == "org"
    assert event.details.definition_id is None
    assert event.details.version_id == "version"
    assert interpreted.records[0].issues[0].code == "INCOMPLETE_FLOW_PAYLOAD"


def test_malformed_database_fields_remain_optional() -> None:
    interpreted = _interpret(
        "17:38:31.0|SOQL_EXECUTE_BEGIN|[1]|Aggregations:not-a-number\n",
        "malformed-database-fields",
    )

    details = interpreted.events[0].details
    assert isinstance(details, DatabaseOperationDetails)
    assert details.aggregations is None
    assert details.query is None


def test_flow_error_and_system_constructor_use_event_specific_layouts() -> None:
    interpreted = _interpret(
        "17:38:31.0|FLOW_CREATE_INTERVIEW_ERROR|could not start|org|definition|version\n"
        "17:38:31.1|FLOW_ELEMENT_ERROR|element failed|Decision|Check Account\n"
        "17:38:31.2|SYSTEM_CONSTRUCTOR_ENTRY|[7]|<init>()\n"
        "17:38:31.3|SYSTEM_CONSTRUCTOR_EXIT|[7]|<init>()\n",
        "event-specific-layouts",
    )

    create_error = interpreted.events[0]
    assert isinstance(create_error.details, FlowDetails)
    assert create_error.details.message == "could not start"
    assert create_error.details.organization_id == "org"
    assert create_error.details.definition_id == "definition"
    assert create_error.details.version_id == "version"
    assert create_error.evidence.source_id == "event-specific-layouts"
    assert create_error.evidence.source_line_start == 1
    assert create_error.evidence.source_line_end == 1

    element_error = interpreted.events[1]
    assert isinstance(element_error.details, FlowDetails)
    assert element_error.details.message == "element failed"
    assert element_error.details.element_type == "Decision"
    assert element_error.details.element_name == "Check Account"
    assert element_error.evidence.source_id == "event-specific-layouts"
    assert element_error.evidence.source_line_start == 2
    assert element_error.evidence.source_line_end == 2

    constructor = interpreted.events[2]
    assert isinstance(constructor.details, ApexDetails)
    assert constructor.details.method == "<init>()"
    assert constructor.details.source_line == 7
    assert interpreted.events[3].details == constructor.details


def test_apex_details_preserves_existing_positional_source_line() -> None:
    details = ApexDetails("unit", "method()", "class-id", 5, type_ref="Type")

    assert details.source_line == 5
    assert details.type_ref == "Type"


@pytest.mark.parametrize(
    ("event_type", "payload", "expected"),
    [
        (
            "SOQL_EXECUTE_BEGIN",
            "[1]|Aggregations:0|SELECT Id FROM Account WHERE Name = 'A|B'",
            "SELECT Id FROM Account WHERE Name = 'A|B'",
        ),
        (
            "SOSL_EXECUTE_BEGIN",
            "[2]|FIND 'A|B' IN ALL FIELDS",
            "FIND 'A|B' IN ALL FIELDS",
        ),
    ],
)
def test_database_query_text_preserves_embedded_pipes(
    event_type: str, payload: str, expected: str
) -> None:
    interpreted = _interpret(f"17:38:31.0|{event_type}|{payload}\n", "queries")

    details = interpreted.events[0].details
    assert isinstance(details, DatabaseOperationDetails)
    assert details.query == expected
