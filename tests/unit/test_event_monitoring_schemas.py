from __future__ import annotations

from dataclasses import fields
from datetime import datetime
from decimal import Decimal
from typing import get_type_hints

import pytest

from salesforce_automation_trace_analyzer.event_monitoring_schemas import (
    APEX_EXECUTION_COLUMNS,
    APEX_EXECUTION_EVENT_TYPE,
    APEX_EXECUTION_MANIFEST,
    APEX_EXECUTION_QUIDDITY_MEANINGS,
    QUEUED_EXECUTION_COLUMNS,
    QUEUED_EXECUTION_EVENT_TYPE,
    QUEUED_EXECUTION_MANIFEST,
)
from salesforce_automation_trace_analyzer.models.event_monitoring import (
    ApexExecutionEvent,
    QueuedExecutionEvent,
)
from salesforce_automation_trace_analyzer.models.event_monitoring_csv import (
    CsvFieldType,
)


# Written out rather than derived, so a change to the schema must be deliberate.
EXPECTED_COLUMNS = [
    ("EVENT_TYPE", "String"),
    ("TIMESTAMP", "String"),
    ("REQUEST_ID", "String"),
    ("ORGANIZATION_ID", "Id"),
    ("USER_ID", "Id"),
    ("RUN_TIME", "Number"),
    ("CPU_TIME", "Number"),
    ("URI", "String"),
    ("SESSION_KEY", "String"),
    ("LOGIN_KEY", "String"),
    ("EXEC_TIME", "Number"),
    ("DB_TOTAL_TIME", "Number"),
    ("CALLOUT_TIME", "Number"),
    ("NUMBER_SOQL_QUERIES", "Number"),
    ("ENTRY_POINT", "String"),
    ("QUIDDITY", "String"),
    ("IS_LONG_RUNNING_REQUEST", "Boolean"),
    ("BOT_ID", "String"),
    ("BOT_SESSION_ID", "String"),
    ("PLANNER_ID", "String"),
    ("TIMESTAMP_DERIVED", "DateTime"),
    ("USER_ID_DERIVED", "Id"),
    ("CLIENT_IP", "String"),
    ("URI_ID_DERIVED", "Id"),
]


def test_columns_are_the_24_documented_names_and_types_in_order() -> None:
    assert [
        (name, field_type.value) for name, field_type in APEX_EXECUTION_COLUMNS
    ] == EXPECTED_COLUMNS
    assert len(APEX_EXECUTION_COLUMNS) == 24
    assert APEX_EXECUTION_EVENT_TYPE == "ApexExecution"


def test_manifest_declares_every_column_as_optional() -> None:
    manifest = APEX_EXECUTION_MANIFEST
    declared = {
        "String": CsvFieldType.STRING,
        "Id": CsvFieldType.STRING,
        "Number": CsvFieldType.DECIMAL,
        "Boolean": CsvFieldType.BOOLEAN,
        "DateTime": CsvFieldType.DATETIME,
    }

    assert manifest.name == "ApexExecution"
    assert manifest.allow_additional_columns is True
    assert manifest.enforce_column_order is False
    assert [column.required for column in manifest.columns] == [False] * 24
    assert [(column.name, column.field_type) for column in manifest.columns] == [
        (name, declared[field_type]) for name, field_type in EXPECTED_COLUMNS
    ]


def test_event_has_one_attribute_per_column() -> None:
    assert [item.name for item in fields(ApexExecutionEvent)] == [
        "evidence",
        *(name.lower() for name, _ in EXPECTED_COLUMNS),
        "status",
    ]


def test_quiddity_meanings_are_the_28_documented_short_codes() -> None:
    assert dict(APEX_EXECUTION_QUIDDITY_MEANINGS) == {
        "A": "ACS Batch Apex",
        "B": "Bulk API and Bulk API 2.0",
        "BA": "Start method of a Batch Apex job",
        "C": "Scheduled Apex",
        "CI": "Commerce Integration",
        "DL": "Discoverable Login page",
        "E": "Inbound Email Service",
        "F": "Future",
        "FC": "Function Callback",
        "H": "Apex REST",
        "I": "Invocable Action",
        "K": "Quick Action",
        "L": "Lightning",
        "M": "Remote Action",
        "P": "Not used in API version 63.0 and later",
        "PEPC": "Platform Event Publish Callback",
        "PI": "Post-install script for a managed package",
        "Q": "Queueable",
        "QTXF": "Transaction Finalizer for Queueable",
        "R": "Synchronous uncategorized",
        "S": "QueryLocator Batch Apex",
        "TA": "Tests Async",
        "TD": "Tests Deployment",
        "TS": "Tests Synchronous",
        "UD": "Undefined",
        "V": "Visualforce",
        "W": "SOAP Webservices",
        "X": "Execute Anonymous",
    }
    assert len(APEX_EXECUTION_QUIDDITY_MEANINGS) == 28


def test_quiddity_meanings_are_read_only() -> None:
    with pytest.raises(TypeError):
        APEX_EXECUTION_QUIDDITY_MEANINGS["Z"] = "invented"  # type: ignore[index]


EXPECTED_QUEUED_COLUMNS = [
    ("EVENT_TYPE", "String"),
    ("TIMESTAMP", "String"),
    ("REQUEST_ID", "String"),
    ("ORGANIZATION_ID", "Id"),
    ("USER_ID", "Id"),
    ("RUN_TIME", "Number"),
    ("CPU_TIME", "Number"),
    ("URI", "String"),
    ("SESSION_KEY", "String"),
    ("LOGIN_KEY", "String"),
    ("USER_TYPE", "String"),
    ("REQUEST_STATUS", "String"),
    ("DB_TOTAL_TIME", "Number"),
    ("JOB_ID", "String"),
    ("ENTRY_POINT", "String"),
    ("TIMESTAMP_DERIVED", "DateTime"),
    ("USER_ID_DERIVED", "Id"),
    ("CLIENT_IP", "String"),
    ("URI_ID_DERIVED", "Id"),
]


def test_queued_columns_are_the_19_names_and_types_in_order() -> None:
    assert [
        (name, field_type.value) for name, field_type in QUEUED_EXECUTION_COLUMNS
    ] == EXPECTED_QUEUED_COLUMNS
    assert len(QUEUED_EXECUTION_COLUMNS) == 19
    assert QUEUED_EXECUTION_EVENT_TYPE == "QueuedExecution"


def test_queued_manifest_declares_every_column_as_optional() -> None:
    manifest = QUEUED_EXECUTION_MANIFEST
    declared = {
        "String": CsvFieldType.STRING,
        "Id": CsvFieldType.STRING,
        "Number": CsvFieldType.DECIMAL,
        "DateTime": CsvFieldType.DATETIME,
    }

    assert manifest.name == "QueuedExecution"
    assert manifest.allow_additional_columns is True
    assert manifest.enforce_column_order is False
    assert [column.required for column in manifest.columns] == [False] * 19
    assert [(column.name, column.field_type) for column in manifest.columns] == [
        (name, declared[field_type]) for name, field_type in EXPECTED_QUEUED_COLUMNS
    ]


def test_queued_event_has_one_attribute_per_column() -> None:
    assert [item.name for item in fields(QueuedExecutionEvent)] == [
        "evidence",
        *(name.lower() for name, _ in EXPECTED_QUEUED_COLUMNS),
        "status",
    ]


def test_queued_event_attribute_types_follow_the_metadata_types() -> None:
    python_types = {"String": str, "Id": str, "Number": Decimal, "DateTime": datetime}
    hints = get_type_hints(QueuedExecutionEvent)

    assert {name: hints[name.lower()] for name, _ in EXPECTED_QUEUED_COLUMNS} == {
        name: python_types[field_type] | None
        for name, field_type in EXPECTED_QUEUED_COLUMNS
    }
