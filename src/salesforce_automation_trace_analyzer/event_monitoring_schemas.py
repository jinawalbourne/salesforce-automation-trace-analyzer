"""Salesforce schema facts for Event Monitoring event types.

ApexExecution and QueuedExecution are defined. Column names, order, and types
are the EventLogFile metadata of a Developer Edition org at API version 68.0.
``QUIDDITY`` meanings are the short codes of the API 68.0 ApexExecution
reference, which are not ``System.Quiddity`` enum names.
"""

from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType

from .models.event_monitoring_csv import (
    CsvColumnSpec,
    CsvFieldType,
    CsvSchemaManifest,
)


class SalesforceFieldType(str, Enum):
    """A field type as Salesforce metadata declares it."""

    STRING = "String"
    ID = "Id"
    NUMBER = "Number"
    BOOLEAN = "Boolean"
    DATETIME = "DateTime"


APEX_EXECUTION_EVENT_TYPE = "ApexExecution"

APEX_EXECUTION_COLUMNS: tuple[tuple[str, SalesforceFieldType], ...] = (
    ("EVENT_TYPE", SalesforceFieldType.STRING),
    ("TIMESTAMP", SalesforceFieldType.STRING),
    ("REQUEST_ID", SalesforceFieldType.STRING),
    ("ORGANIZATION_ID", SalesforceFieldType.ID),
    ("USER_ID", SalesforceFieldType.ID),
    ("RUN_TIME", SalesforceFieldType.NUMBER),
    ("CPU_TIME", SalesforceFieldType.NUMBER),
    ("URI", SalesforceFieldType.STRING),
    ("SESSION_KEY", SalesforceFieldType.STRING),
    ("LOGIN_KEY", SalesforceFieldType.STRING),
    ("EXEC_TIME", SalesforceFieldType.NUMBER),
    ("DB_TOTAL_TIME", SalesforceFieldType.NUMBER),
    ("CALLOUT_TIME", SalesforceFieldType.NUMBER),
    ("NUMBER_SOQL_QUERIES", SalesforceFieldType.NUMBER),
    ("ENTRY_POINT", SalesforceFieldType.STRING),
    ("QUIDDITY", SalesforceFieldType.STRING),
    ("IS_LONG_RUNNING_REQUEST", SalesforceFieldType.BOOLEAN),
    ("BOT_ID", SalesforceFieldType.STRING),
    ("BOT_SESSION_ID", SalesforceFieldType.STRING),
    ("PLANNER_ID", SalesforceFieldType.STRING),
    ("TIMESTAMP_DERIVED", SalesforceFieldType.DATETIME),
    ("USER_ID_DERIVED", SalesforceFieldType.ID),
    ("CLIENT_IP", SalesforceFieldType.STRING),
    ("URI_ID_DERIVED", SalesforceFieldType.ID),
)

QUEUED_EXECUTION_EVENT_TYPE = "QueuedExecution"

# REQUEST_ID and JOB_ID are declared String, so neither is checked as an Id.
QUEUED_EXECUTION_COLUMNS: tuple[tuple[str, SalesforceFieldType], ...] = (
    ("EVENT_TYPE", SalesforceFieldType.STRING),
    ("TIMESTAMP", SalesforceFieldType.STRING),
    ("REQUEST_ID", SalesforceFieldType.STRING),
    ("ORGANIZATION_ID", SalesforceFieldType.ID),
    ("USER_ID", SalesforceFieldType.ID),
    ("RUN_TIME", SalesforceFieldType.NUMBER),
    ("CPU_TIME", SalesforceFieldType.NUMBER),
    ("URI", SalesforceFieldType.STRING),
    ("SESSION_KEY", SalesforceFieldType.STRING),
    ("LOGIN_KEY", SalesforceFieldType.STRING),
    ("USER_TYPE", SalesforceFieldType.STRING),
    ("REQUEST_STATUS", SalesforceFieldType.STRING),
    ("DB_TOTAL_TIME", SalesforceFieldType.NUMBER),
    ("JOB_ID", SalesforceFieldType.STRING),
    ("ENTRY_POINT", SalesforceFieldType.STRING),
    ("TIMESTAMP_DERIVED", SalesforceFieldType.DATETIME),
    ("USER_ID_DERIVED", SalesforceFieldType.ID),
    ("CLIENT_IP", SalesforceFieldType.STRING),
    ("URI_ID_DERIVED", SalesforceFieldType.ID),
)

# The generic manifest has no Id type, so Id columns are declared as strings.
_CSV_FIELD_TYPES = {
    SalesforceFieldType.STRING: CsvFieldType.STRING,
    SalesforceFieldType.ID: CsvFieldType.STRING,
    SalesforceFieldType.NUMBER: CsvFieldType.DECIMAL,
    SalesforceFieldType.BOOLEAN: CsvFieldType.BOOLEAN,
    SalesforceFieldType.DATETIME: CsvFieldType.DATETIME,
}


def _manifest(
    name: str, columns: tuple[tuple[str, SalesforceFieldType], ...]
) -> CsvSchemaManifest:
    # Every column is optional, extras are allowed, and order is not enforced.
    return CsvSchemaManifest(
        name=name,
        columns=tuple(
            CsvColumnSpec(
                column, required=False, field_type=_CSV_FIELD_TYPES[field_type]
            )
            for column, field_type in columns
        ),
        allow_additional_columns=True,
        enforce_column_order=False,
    )


APEX_EXECUTION_MANIFEST = _manifest(APEX_EXECUTION_EVENT_TYPE, APEX_EXECUTION_COLUMNS)
QUEUED_EXECUTION_MANIFEST = _manifest(
    QUEUED_EXECUTION_EVENT_TYPE, QUEUED_EXECUTION_COLUMNS
)

APEX_EXECUTION_QUIDDITY_MEANINGS: Mapping[str, str] = MappingProxyType(
    {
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
)
