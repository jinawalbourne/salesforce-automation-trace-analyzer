"""QueuedExecution models and the record pairing rule."""

from __future__ import annotations

import io
from dataclasses import FrozenInstanceError, MISSING, fields, replace
from types import NoneType
from typing import get_args, get_type_hints

import pytest

from salesforce_automation_trace_analyzer.event_monitoring_csv_ingestion import (
    ingest_csv,
)
from salesforce_automation_trace_analyzer.event_monitoring_csv_parsing import (
    parse_csv,
)
from salesforce_automation_trace_analyzer.event_monitoring_interpretation import (
    interpret_event_log,
)
from salesforce_automation_trace_analyzer.event_monitoring_schemas import (
    QUEUED_EXECUTION_COLUMNS,
    QUEUED_EXECUTION_EVENT_TYPE,
)
from salesforce_automation_trace_analyzer.models.event_monitoring import (
    ApexExecutionEvent,
    EventRecord,
    EventRecordDisposition,
    FieldState,
    InterpretedEvent,
    InterpretedEventLog,
    QueuedExecutionEvent,
)
from salesforce_automation_trace_analyzer.models.event_monitoring_csv import (
    CsvEvidence,
)
from salesforce_automation_trace_analyzer.models.evidence import EvidenceStatus


ATTRIBUTES = [name.lower() for name, _ in QUEUED_EXECUTION_COLUMNS]
EVIDENCE = CsvEvidence("source", 2, 2, 1)
# Invented, and distinct per attribute so a swap or a leak is visible.
MARKERS = {name: f"marker-{position}-{name}" for position, name in enumerate(ATTRIBUTES)}


def _event() -> QueuedExecutionEvent:
    return QueuedExecutionEvent(evidence=EVIDENCE, **MARKERS)


def _interpret(text: str) -> InterpretedEventLog:
    source = ingest_csv(io.BytesIO(text.encode()), filename="events.csv")
    return interpret_event_log(parse_csv(source, source_id="source"))


def _queued_record(
    raw_values: tuple[str, ...], invalid_columns: tuple[str, ...] = ()
) -> EventRecord:
    return EventRecord(
        EVIDENCE,
        EventRecordDisposition.QUEUED_EXECUTION,
        raw_values,
        invalid_columns=invalid_columns,
        event=_event(),
    )


def test_every_attribute_is_stored_unchanged_and_observed() -> None:
    event = _event()

    assert event.evidence is EVIDENCE
    assert {name: getattr(event, name) for name in ATTRIBUTES} == MARKERS
    assert event.status is EvidenceStatus.OBSERVED


def test_every_column_attribute_is_required() -> None:
    required = [item.name for item in fields(QueuedExecutionEvent) if item.default is MISSING]

    assert required == ["evidence", *ATTRIBUTES]


def test_event_is_immutable_and_slotted() -> None:
    event = _event()

    with pytest.raises(FrozenInstanceError):
        event.job_id = "changed"  # type: ignore[misc]
    assert not hasattr(event, "__dict__")


def test_no_source_attribute_appears_in_any_repr() -> None:
    record = _queued_record(tuple(MARKERS.values()))
    log = replace(
        _interpret(",".join(name for name, _ in QUEUED_EXECUTION_COLUMNS) + "\n"),
        target_event_type=QUEUED_EXECUTION_EVENT_TYPE,
        records=(record,),
    )

    assert [item.name for item in fields(QueuedExecutionEvent) if item.repr] == [
        "evidence",
        "status",
    ]
    for shown in (record.event, record, log):
        assert "marker-" not in repr(shown)
        assert "marker-" not in str(shown)
    assert repr(EVIDENCE) in repr(record.event)


def test_event_union_is_exactly_the_two_event_classes() -> None:
    assert len(get_args(InterpretedEvent)) == 2
    assert set(get_args(InterpretedEvent)) == {
        ApexExecutionEvent,
        QueuedExecutionEvent,
    }
    assert set(get_args(get_type_hints(EventRecord)["event"])) == {
        ApexExecutionEvent,
        QueuedExecutionEvent,
        NoneType,
    }
    assert EventRecordDisposition.QUEUED_EXECUTION.value == "QUEUED_EXECUTION"


def test_interpreter_pairs_each_disposition_with_its_event_class() -> None:
    log = _interpret(
        "EVENT_TYPE,JOB_ID\n"
        "ApexExecution,a\n"
        "QueuedExecution,b\n"
        ",c\n"
        "short\n"
    )

    assert [(record.disposition, type(record.event)) for record in log.records] == [
        (EventRecordDisposition.APEX_EXECUTION, ApexExecutionEvent),
        (EventRecordDisposition.OTHER_EVENT_TYPE, NoneType),
        (EventRecordDisposition.MISSING_EVENT_TYPE, NoneType),
        (EventRecordDisposition.WIDTH_MISMATCH, NoneType),
    ]
    assert log.target_event_type == "ApexExecution"


# Written out rather than derived from the model's own table.
VALID_PAIRS = {
    (EventRecordDisposition.APEX_EXECUTION, ApexExecutionEvent),
    (EventRecordDisposition.QUEUED_EXECUTION, QueuedExecutionEvent),
    (EventRecordDisposition.OTHER_EVENT_TYPE, NoneType),
    (EventRecordDisposition.MISSING_EVENT_TYPE, NoneType),
    (EventRecordDisposition.WIDTH_MISMATCH, NoneType),
}
ALL_PAIRS = [
    (disposition, event_class)
    for disposition in EventRecordDisposition
    for event_class in (ApexExecutionEvent, QueuedExecutionEvent, NoneType)
]


def _event_of(event_class: type) -> object:
    if event_class is NoneType:
        return None
    names = [item.name for item in fields(event_class)]
    return event_class(
        evidence=EVIDENCE,
        **{name: f"marker-{name}" for name in names if name not in ("evidence", "status")},
    )


def test_every_disposition_has_exactly_one_valid_event_class() -> None:
    assert sorted(disposition for disposition, _ in VALID_PAIRS) == sorted(
        EventRecordDisposition
    )
    assert len(ALL_PAIRS) == 15
    assert VALID_PAIRS <= set(ALL_PAIRS)


@pytest.mark.parametrize(
    ("disposition", "event_class"), [pair for pair in ALL_PAIRS if pair in VALID_PAIRS]
)
def test_valid_pairing_is_accepted(
    disposition: EventRecordDisposition, event_class: type
) -> None:
    event = _event_of(event_class)

    record = EventRecord(EVIDENCE, disposition, ("marker-raw",), event=event)

    assert record.event is event
    assert record.disposition is disposition


@pytest.mark.parametrize(
    ("disposition", "event_class"),
    [pair for pair in ALL_PAIRS if pair not in VALID_PAIRS],
)
def test_invalid_pairing_is_rejected_without_source_values(
    disposition: EventRecordDisposition, event_class: type
) -> None:
    with pytest.raises(ValueError) as raised:
        EventRecord(
            EVIDENCE, disposition, ("marker-raw",), event=_event_of(event_class)
        )

    assert str(raised.value) == (
        f"A record with disposition {disposition.value} cannot hold "
        f"{event_class.__name__}."
    )


def test_a_value_that_is_not_an_event_is_rejected_without_showing_it() -> None:
    with pytest.raises(ValueError) as raised:
        EventRecord(
            EVIDENCE,
            EventRecordDisposition.APEX_EXECUTION,
            (),
            event="marker-value",  # type: ignore[arg-type]
        )

    assert str(raised.value) == (
        "A record with disposition APEX_EXECUTION cannot hold str."
    )


@pytest.mark.parametrize(
    "disposition",
    [
        "APEX_EXECUTION",
        "OTHER_EVENT_TYPE",
        "NONSENSE",
        "marker-disposition",
        None,
        1,
        FieldState.PRESENT,
    ],
)
@pytest.mark.parametrize("event_class", [ApexExecutionEvent, NoneType])
def test_disposition_must_be_a_member_and_is_not_converted(
    disposition: object, event_class: type
) -> None:
    with pytest.raises(ValueError) as raised:
        EventRecord(
            EVIDENCE,
            disposition,  # type: ignore[arg-type]
            (),
            event=_event_of(event_class),
        )

    assert str(raised.value) == (
        "EventRecord disposition must be an EventRecordDisposition, "
        f"not {type(disposition).__name__}."
    )


def test_replacing_a_field_checks_the_pairing_again() -> None:
    record = _queued_record(())

    with pytest.raises(ValueError):
        replace(record, disposition=EventRecordDisposition.APEX_EXECUTION)
    with pytest.raises(ValueError):
        replace(record, event=None)


def test_queued_record_keeps_field_states_and_raw_values() -> None:
    log = _interpret("REQUEST_STATUS,RUN_TIME,JOB_ID\n")
    record = _queued_record(("", "x", "job"), invalid_columns=("RUN_TIME",))
    log = replace(log, records=(record,))

    assert log.field_state(record, "REQUEST_STATUS") is FieldState.BLANK
    assert log.field_state(record, "RUN_TIME") is FieldState.INVALID
    assert log.field_state(record, "JOB_ID") is FieldState.PRESENT
    assert log.field_state(record, "URI") is FieldState.MISSING
    assert log.raw_value(record, "RUN_TIME") == "x"


@pytest.mark.parametrize(
    "text",
    [
        "EVENT_TYPE\n",
        "EVENT_TYPE\nQueuedExecution\n",
        "OTHER\nvalue\n",
    ],
    ids=["no-records", "only-other-type", "no-event-type-column"],
)
def test_target_event_type_is_set_when_nothing_matches(text: str) -> None:
    log = _interpret(text)

    assert log.target_event_type == "ApexExecution"
    assert not any(record.event for record in log.records)


def test_target_event_type_has_no_default() -> None:
    declared = {item.name: item for item in fields(InterpretedEventLog)}

    assert declared["target_event_type"].default is MISSING
    assert declared["target_event_type"].repr is True
