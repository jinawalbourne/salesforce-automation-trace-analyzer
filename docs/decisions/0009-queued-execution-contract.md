# ADR 0009: QueuedExecution Interpretation Contract

## Status

Accepted and implemented for Milestone 8B-2.

## Context

Milestone 8B-1 interprets one Salesforce event type, ApexExecution (ADR 0008).
Salesforce logs queued work under a separate event type, QueuedExecution, with
its own columns. An ApexExecution record, whatever its `QUIDDITY`, is not a
QueuedExecution record, so the type needs its own schema and interpretation.

### Evidence

Verified against Salesforce API version 68.0. The initial sample contains three
records from a Batch Apex probe, with REQUEST_STATUS blank. It establishes no
execution outcome and does not cover failures, Queueable or Future jobs.

- **Column names, order, and types:** EventLogFile metadata returned by a
  Developer Edition org for API version 68.0, as supplied by the project owner.
  It was not checked against Salesforce's published QueuedExecution reference.
- **Value forms:** one export from that org (see below). That the three records
  come from a Batch Apex probe is the project owner's knowledge; nothing in the
  code derives it.

## Decision

```text
ingest_csv() -> IngestedCsv -> parse_csv() -> ParsedCsv
    -> interpret_queued_execution_log() -> InterpretedEventLog
```

`interpret_queued_execution_log(parsed: ParsedCsv) -> InterpretedEventLog` is
the public entry point. The caller chooses it; the event type is never detected
from the data. It does not raise for anything in the data.

`QUEUED_EXECUTION_COLUMNS` and `QUEUED_EXECUTION_MANIFEST` are in
`event_monitoring_schemas.py`. The Milestone 8A modules and the debug-log
pipeline are unchanged. Nothing else uses these modules yet.

### Schema

| # | Column | Salesforce type |
|---|---|---|
| 1 | `EVENT_TYPE` | String |
| 2 | `TIMESTAMP` | String |
| 3 | `REQUEST_ID` | String |
| 4 | `ORGANIZATION_ID` | Id |
| 5 | `USER_ID` | Id |
| 6 | `RUN_TIME` | Number |
| 7 | `CPU_TIME` | Number |
| 8 | `URI` | String |
| 9 | `SESSION_KEY` | String |
| 10 | `LOGIN_KEY` | String |
| 11 | `USER_TYPE` | String |
| 12 | `REQUEST_STATUS` | String |
| 13 | `DB_TOTAL_TIME` | Number |
| 14 | `JOB_ID` | String |
| 15 | `ENTRY_POINT` | String |
| 16 | `TIMESTAMP_DERIVED` | DateTime |
| 17 | `USER_ID_DERIVED` | Id |
| 18 | `CLIENT_IP` | String |
| 19 | `URI_ID_DERIVED` | Id |

The manifest declares every column optional, allows others, and does not enforce
order. It therefore accepts other headers too and does not identify the event
type. The interpreter does not require it.

### Shared interpretation

Both event types use one private core in `event_monitoring_interpretation.py`.
Each supplies a fixed definition: the `EVENT_TYPE` value, the column table, the
disposition, and a function that builds the event. The core handles column
matching, issues, routing, and conversion. There is no registry or plugin
mechanism. The QueuedExecution builder passes the converted values through
unchanged.

### Models

`QueuedExecutionEvent` holds the record's `CsvEvidence`, one attribute per
column named in lower case, and an `OBSERVED` status. An attribute is `None`
when its column is missing, blank, or invalid.

It has no outcome, job-kind, or timing-unit attribute.

- `EventRecord.event` is `ApexExecutionEvent | QueuedExecutionEvent | None`.
- `EventRecord` requires `disposition` to be an `EventRecordDisposition`
  member; strings are not converted. `APEX_EXECUTION` requires an
  `ApexExecutionEvent`, `QUEUED_EXECUTION` a `QueuedExecutionEvent`, and every
  other disposition no event. Anything else raises `ValueError`.
- `InterpretedEventLog.target_event_type` records the `EVENT_TYPE` the source
  was interpreted as, including when no record matches. It is not checked
  against the records when a log is built by hand.

### Routing

Every CSV record yields one `EventRecord`, in source order. Its disposition is
decided in this order:

| Disposition | Condition |
|---|---|
| `WIDTH_MISMATCH` | Field count differs from the header; nothing is mapped by position |
| `MISSING_EVENT_TYPE` | `EVENT_TYPE` is blank, or the column is absent |
| `OTHER_EVENT_TYPE` | `EVENT_TYPE` is not exactly `QueuedExecution` |
| `QUEUED_EXECUTION` | Otherwise; only these records have an event |

Matching is exact, without trimming or case folding. Using the wrong entry point
for a file is not an error: its records are marked `OTHER_EVENT_TYPE`, each with
an informational issue.

### Conversion and validation

Columns are matched by exact header name, in any order. A blank value is exactly
the empty string; it becomes `None` with no issue. A non-blank value that fails
its rule becomes `None` with an `INVALID_VALUE` issue. The raw text is kept
either way.

| Salesforce type | Rule | Result |
|---|---|---|
| String | None | The exact text |
| Id | 15 or 18 ASCII letters or digits | The exact text |
| Number | The grammar below, representable as a finite value | `Decimal` |
| DateTime | Exactly `YYYY-MM-DDTHH:MM:SS.sssZ`, a real date, hour 00-23 | UTC `datetime` |

```text
number = [ "+" | "-" ] digits [ "." digits ] [ ( "e" | "E" ) [ "+" | "-" ] digits ]
digits = one or more ASCII digits (0-9)
```

- `REQUEST_ID` and `JOB_ID` are Strings, so neither is checked as an Id, even
  where a value looks like one.
- `TIMESTAMP` is a String and is neither parsed nor checked.
- `REQUEST_STATUS` is kept as text. A blank value says nothing about success or
  failure.
- `ENTRY_POINT` is kept as text. No job kind is derived from it or from
  `JOB_ID`.
- Numbers have no unit, range, or integer rule. The unit of `DB_TOTAL_TIME` has
  not been verified and no value is converted. The caution about very large
  exponents in ADR 0008 applies.
- No fields are compared with each other.

`field_state()` distinguishes `PRESENT`, `BLANK`, `MISSING`, `INVALID`, and
`UNMAPPED` (wrong-width record). Each absent column is reported once for the
file; additional columns are reported once each and stay available
uninterpreted. Issue codes and severities are those of ADR 0008, without
`UNDOCUMENTED_QUIDDITY`.

## Differences from ApexExecution

| | ApexExecution | QueuedExecution |
|---|---|---|
| Columns | 24 | 19 |
| Shared columns | 16, with the same types | 16, with the same types |
| Only in this type | `EXEC_TIME`, `CALLOUT_TIME`, `NUMBER_SOQL_QUERIES`, `QUIDDITY`, `IS_LONG_RUNNING_REQUEST`, `BOT_ID`, `BOT_SESSION_ID`, `PLANNER_ID` | `USER_TYPE`, `REQUEST_STATUS`, `JOB_ID` |
| `QUIDDITY` handling | Documented short-code meanings | None |
| Boolean conversion | One column | No Boolean column |
| Entry point | `interpret_event_log()` | `interpret_queued_execution_log()` |

## Raw evidence and privacy

Records can hold session keys, login keys, IP addresses, and identifiers.

- Each record keeps the decoded fields unchanged and the parser's `CsvEvidence`.
  Keep the `ParsedCsv` to resolve evidence with `record_text()`.
- `raw_value()` and `field_state()` follow the record-ownership rules of
  ADR 0008.
- `repr` of the interpretation models omits source values and header text, and
  issue messages never contain them. The values remain readable as attributes,
  and `dataclasses.asdict()` includes them.
- `repr` of the Milestone 8A objects **does** show raw content. Do not log them.
- Never commit real exports. Test fixtures are invented.

## Validation against a Salesforce export

One export from the org was run through the public ingestion, parsing, and
interpretation functions. It is not in the repository, so the tests do not
repeat this check.

- Three records; 19 columns matching the metadata in name and order.
- All three `QUEUED_EXECUTION`; no parser diagnostics, interpretation issues,
  or additional columns.
- In each record 14 columns were present and 5 blank: `SESSION_KEY`,
  `LOGIN_KEY`, `REQUEST_STATUS`, `CLIENT_IP`, and `URI_ID_DERIVED`.
- Converted values agreed with the raw text, and each evidence span resolved to
  its own record.
- Forms seen: `TIMESTAMP` as 14 digits, a point, and 3 digits;
  `TIMESTAMP_DERIVED` as required above; numbers as non-negative integers;
  a 22-character `REQUEST_ID`. The file was UTF-8 without a byte-order mark,
  with LF line endings, a quoted header, and no final newline.

## Limitations

- This is not comprehensive coverage of QueuedExecution. Three records from one
  export of one org do not show other forms; those fail safe, as an issue with
  the raw value kept.
- The 5 blank columns have never been observed with a value.
- The schema is for API version 68.0; the file does not state its version.
- Duplicate headers, malformed quoting, and oversized fields reject the whole
  file before interpretation (ADR 0007).
- Memory use of QueuedExecution interpretation has not been measured.
- There is no correlation with other events or logs, causal inference,
  transaction reconstruction, or merging of files, and no reporting or UI.
