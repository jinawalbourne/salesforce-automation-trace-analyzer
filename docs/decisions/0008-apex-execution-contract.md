# ADR 0008: ApexExecution Interpretation Contract

## Status

Accepted and implemented for Milestone 8B-1.

## Context

Milestone 8A parses Event Monitoring CSV without knowing what any column means
(ADR 0007). Milestone 8B-1 adds interpretation of one Salesforce event type,
ApexExecution, on top of it.

### Evidence

- **Column names, order, and types:** EventLogFile metadata returned by a
  Developer Edition org for API version 68.0, with 24 columns.
- **Value forms:** a profile of one ApexExecution export of a few records from
  that org. Its header matched the metadata. Only the `QUIDDITY` codes `Q` and
  `X` and the Boolean literal `0` appeared. Several columns were always blank.
- **`QUIDDITY` meanings:** the short codes of the API 68.0 ApexExecution
  reference, as supplied by the project owner:
  <https://developer.salesforce.com/docs/platform/object-reference/references/eventlogfile-supported-event-types/v68.0/object-eventlogfile-apexexecution.html>

## Decision

```text
ingest_csv() -> IngestedCsv -> parse_csv() -> ParsedCsv
    -> interpret_event_log() -> InterpretedEventLog
```

`event_monitoring_schemas.py` holds the column table, an optional manifest, and
the `QUIDDITY` meanings. `event_monitoring_interpretation.py` holds the
interpreter and `models/event_monitoring.py` its models. The Milestone 8A
modules and the debug-log pipeline are unchanged. Nothing else uses these
modules yet.

Milestone 8B-2 moved the record and column handling into a core that
QueuedExecution shares (ADR 0009). It also added
`InterpretedEventLog.target_event_type` and a check that a record's disposition
matches its event. The rules for interpreting ApexExecution did not change.

### Records

- Every CSV record yields one `EventRecord`, in source order, with the parser's
  `CsvEvidence` and the decoded fields unchanged.
- Each record has one disposition, decided in this order:

  | Disposition | Condition |
  |---|---|
  | `WIDTH_MISMATCH` | Field count differs from the header; nothing is mapped by position |
  | `MISSING_EVENT_TYPE` | `EVENT_TYPE` is blank, or the column is absent |
  | `OTHER_EVENT_TYPE` | `EVENT_TYPE` is not exactly `ApexExecution` |
  | `APEX_EXECUTION` | Otherwise; only these records have an `ApexExecutionEvent` |

- Events have `OBSERVED` status.
- `raw_value()` and `field_state()` accept a record only if it is the exact
  same object as one in that log's `records`; otherwise they raise
  `ValueError`. A matching source ID or an equal value is not enough.
  - Records from a second interpretation of the same source are not
    interchangeable.
  - Individually copied or pickled records are not accepted.
  - Copying or pickling the complete log keeps its records owned by the copy.
  - Filtered or reordered collections of the same record objects are
    supported.
- A `QUIDDITY` of `Q` on an ApexExecution record says how that Apex ran. It is
  not a QueuedExecution record.

### Columns

- Columns are matched by exact header name, in any order, without trimming or
  case folding.
- The manifest declares all 24 columns optional, allows others, and does not
  enforce order. The interpreter does not require it.
- Each absent column is reported once for the file. Additional columns are
  reported once each and their values stay available uninterpreted.
- `field_state()` distinguishes `PRESENT`, `BLANK`, `MISSING`, `INVALID`, and
  `UNMAPPED` (wrong-width record). Values are validated only in
  `APEX_EXECUTION` records, so `PRESENT` elsewhere means non-blank.

### Conversion

A blank value is exactly the empty string; it becomes `None` with no issue. A
non-blank value that fails its rule becomes `None` with an `INVALID_VALUE`
issue. The raw text is kept either way.

| Salesforce type | Rule | Result |
|---|---|---|
| String | None | The exact text |
| Id | 15 or 18 ASCII letters or digits | The exact text |
| Number | The grammar below, representable as a finite value | `Decimal` |
| Boolean | Exactly `0` | `False` |
| DateTime | Exactly `YYYY-MM-DDTHH:MM:SS.sssZ`, a real date, hour 00-23 | UTC `datetime` |

The accepted numeric grammar is:

```text
number = [ "+" | "-" ] digits [ "." digits ] [ ( "e" | "E" ) [ "+" | "-" ] digits ]
digits = one or more ASCII digits (0-9)
```

`.5` and `5.` are rejected: a decimal point needs digits on both sides.

- `TIMESTAMP` is declared as a String, so it is neither parsed nor checked.
- An Id check is structural only. It says nothing about whether the record
  exists or what object it belongs to.
- No range, unit, or integer rule applies to numbers, so very large finite
  exponents such as `1e999999999` are accepted. Consumers must not convert such
  a value with `int()` or use it in any operation whose time or memory grows
  with its magnitude without bounding it first.
- No literal for true has been observed, so none is accepted. Until one is
  verified, a long-running request would appear as an invalid value.
- Patterns are checked before `Decimal` and `datetime.fromisoformat`, which
  both accept more forms than these.

### `QUIDDITY`

A non-blank code becomes `Quiddity(code, meaning)`. Matching is exact and
case-sensitive. An undocumented code keeps its text, has no meaning, and raises
an informational issue. `P` is recorded only as "Not used in API version 63.0
and later"; what it meant before that is not recorded. No synchronous or
asynchronous grouping is derived, and these codes are not `System.Quiddity`
enum names.

### Issues

`InterpretationIssue` values are separate from the parser's `CsvDiagnostic`
values, which are carried over unchanged in `parser_diagnostics`.

| Code | Severity | Scope |
|---|---|---|
| `MISSING_COLUMN` | Warning | File |
| `ADDITIONAL_COLUMN` | Info | File |
| `INVALID_VALUE` | Warning | Record |
| `UNRECOGNIZED_EVENT_TYPE` | Info | Record |
| `UNDOCUMENTED_QUIDDITY` | Info | Record |

A blank `EVENT_TYPE` and a width mismatch add no issue: the disposition records
the first, and the parser diagnostic the second.

## Sensitive information

Records can hold session keys, login keys, IP addresses, and identifiers.

- `repr` of the interpretation models omits source values and header text, and
  issue messages never contain them. The values remain readable as attributes,
  and `dataclasses.asdict()` includes them.
- `InterpretedEventLog` shows its `source_id` and `filename`.
- `repr` of the Milestone 8A objects (`IngestedCsv`, `ParsedCsv`, `CsvRecord`)
  **does** show raw content. Do not log them.
- Never commit real exports. Test fixtures are invented.

## Limitations

- Value forms come from one small export of one org. Other forms fail safe, as
  an issue with the raw value kept.
- Blank-only columns in that export have never been observed with a value.
- The schema is for API version 68.0; the file does not state its version.
- A file of another event type is not detected as a whole: it produces
  missing-column warnings and `OTHER_EVENT_TYPE` records.
- Duplicate headers, malformed quoting, and oversized fields reject the whole
  file before interpretation (ADR 0007).
- The source text is not held by `InterpretedEventLog`; keep the `ParsedCsv` to
  call `record_text()`.
- Interpretation adds memory on top of the parsed result, which must be kept to
  resolve evidence (parser memory use is described in ADR 0007). In a
  `tracemalloc` measurement of a 3.4 MB synthetic file of 20,000 records,
  parsing retained about 27 MB and interpretation added about 23 MB. Real
  exports of that size have not been measured.
- `interpret_event_log()` does not interpret QueuedExecution records; they have
  their own entry point (ADR 0009).
- There is no correlation, causal inference, transaction reconstruction, or
  merging of files, and no reporting or UI.
