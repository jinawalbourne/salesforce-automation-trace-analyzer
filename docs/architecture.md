# Architecture

## Purpose

The Salesforce Automation Trace Analyzer is an offline-first Python application
that turns local Salesforce automation trace content into structured findings
and human-readable reports.

## Boundaries

The core is divided into these boundaries:

- **Ingestion** accepts local `.log` and `.txt` paths or compatible file-like
  inputs and produces an in-memory raw input representation. It does not call
  Salesforce or a network service.
- **Parsing** consumes `IngestedLog` and creates lossless structured trace
  records. Unknown, malformed, and unstructured lines are retained, with
  diagnostics for parsing problems rather than being silently discarded.
- **Models** contains dataclasses representing trace data, diagnostics,
  analysis inputs, findings, and results.
- **Interpretation** adapts parser records into parser-independent domain events
  and retains one evidence reference for every parser record.
- **Analysis** performs independent, deterministic reasoning over domain models.
- **Diagnostic analysis** converts domain evidence and existing analysis
  summaries into structured, evidence-backed findings without causal inference.
- **Reporting** composes existing analysis summaries and diagnostic findings
  into an immutable `AnalysisReport`, a deterministic JSON-compatible mapping,
  JSON, or Markdown. It does not own analysis logic, add findings, or include
  raw log excerpts by default.
- **Application orchestration** runs the existing pipeline for caller-identified
  sources and returns an `AnalysisReport`. It is independent of Streamlit.
- **UI** contains the Streamlit presentation layer. It renders existing report
  values, handles local upload interaction, and does not own domain logic.
- **Event Monitoring CSV ingestion and parsing** form a separate, schema-neutral
  pipeline for `.csv` input. They are not used by the debug-log interpretation,
  analysis, reporting, application orchestration, or the UI.
- **Event Monitoring interpretation** adapts parsed CSV records of two approved
  Salesforce event types, ApexExecution and QueuedExecution, into
  evidence-backed models. Nothing else consumes it yet.

## Dependency direction

Core code should not depend on the UI. Presentation code may depend on reporting
and application-facing core behavior, while parsing and analysis should remain
usable directly from tests.

```text
Streamlit UI -> application -> reporting -> diagnostics -> analysis -> models
             application -> ingestion -> parsing -> interpretation -> models
             reporting -> analysis
                              diagnostics -> models
                              interpretation -> models
parsing -> interpretation
ingestion -> raw input
CSV parsing -> CSV ingestion output -> CSV models
Event Monitoring interpretation -> parsed CSV -> Event Monitoring models
```

This diagram describes responsibilities, not an implementation requirement for
specific modules. New boundaries should be introduced only when they contain
real behavior.

## Operating constraints

- Processing is local and in memory.
- There is no initial Salesforce API integration.
- Logs are not sent to external AI services or other remote services.
- There is no database, Docker deployment, or unnecessary infrastructure.
- Runtime dependencies should remain at the Python standard library unless an
  addition is explicitly approved.

## Data-model approach

Python dataclasses are the default representation for domain objects. Models may
use `frozen=True` and `slots=True` when appropriate, but mutability is decided
per model rather than imposed universally.

The input contract is defined in Milestone 1. The parser uses small,
parser-specific dataclasses. Milestone 3 domain models are independent of those
parser types; `interpretation.py` is the adapter between them.

Evidence references use a caller-supplied unique source ID and 1-based source
line locations. Domain models do not duplicate raw source text. The caller must
retain the corresponding `ParsedTrace` objects, or an equivalent source
registry, to resolve evidence references for reporting.

`InterpretedTrace.diagnostics` preserves every parser diagnostic as a
parser-independent `DomainDiagnostic` in original order. Each diagnostic keeps
its code, message, severity, source identity, and exact source line span.
Parser diagnostics are distinct from `DomainValidationIssue` values attached to
individual record interpretations; the latter describe domain-level
incompleteness and do not replace parser diagnostics.

Evidence status (`OBSERVED`, `INFERRED`, `NOT_OBSERVED`, `UNKNOWN`) is separate
from execution outcome (`SUCCESS`, `FAILED`, `UNKNOWN`). Initial Milestone 3
operations use observed evidence only. An observed exception has unknown
execution outcome; `FATAL_ERROR` and Flow element error/fault records are
explicit failed observations but do not establish whole-transaction failure.
Analysis preserves caller input order across sources and physical record order
within each source. It rejects duplicate source IDs and does not create global
chronology, causal links, transaction reconstruction, parent-child relations,
or durations from paired events or timestamp proximity.

`count_events` reports `interpreted_events` as all records containing a
`DomainEvent`, including incomplete events. Its `complete_events` and
`incomplete_events` fields distinguish those cases explicitly.

Milestone 4 diagnostic analysis exposes `diagnose_traces()` and returns a tuple
of `AnalysisFinding` objects. Findings preserve caller source order, physical
line order, and same-line priority. Parser diagnostics and domain validation
issues are emitted separately. Explicit exceptions, fatal errors, and Flow
element failures are observed findings; high governor-limit usage is an
`INFERRED` threshold classification based only on valid explicit `used` and
`limit` values. The threshold is finite and inclusive from 0.0 through 1.0,
with a default of 0.80. Diagnostic analysis does not emit platform-event-
specific findings yet and does not infer causality, transactions, event pairs,
parent-child relationships, or global chronology.

Milestone 5 reporting consumes the existing six analysis summaries and the
exact tuple returned by `diagnose_traces()` through `build_report()`. The
report retains caller-supplied source order, separate per-source timelines,
finding evidence, parser diagnostic counts, and domain validation issue
counts. `report_to_dict()` performs explicit standard-library conversion;
`report_to_json()` emits sorted-key Unicode JSON, and `report_to_markdown()`
renders the fixed report sections with escaped source-derived text. Reporting
does not reorder, filter, deduplicate, reinterpret, or regenerate findings in
the report or its JSON. Markdown and the UI present parser diagnostics after
other findings, in groups that keep every evidence reference (ADR 0013).
Reports omit raw log lines by default, but structured fields and messages can
still contain sensitive Salesforce information; reports are not sanitized.
Reports remain local and in memory, with no persistence or external
transmission.

Milestone 6 adds a root `app.py` Streamlit entrypoint and a
Streamlit-independent `application.py` orchestration module. The application
accepts caller-identified paths or file-like uploads, runs ingestion, parsing,
interpretation, and reporting, and assigns the UI's uploaded files ordinal
source IDs such as `upload-1` and `upload-2`. Duplicate filenames remain
distinct because filenames are metadata rather than source identity.

The UI stores only the completed `AnalysisReport` and necessary error state in
Streamlit session state. It does not use `st.cache_data` for uploads or write
uploaded logs to disk. Invalid batches do not produce partial reports; the
relevant typed error is shown and any previous report is cleared. Source-
derived strings are rendered as plain text, raw log lines are not displayed by
default, and export buttons delegate to the existing reporting serializers.
Streamlit usage telemetry is disabled in the project configuration. The UI is
local-only and does not add Salesforce APIs, external services, persistence,
authentication, or causal/transaction visualization.

Milestone 7 extends the existing synchronous event interpretation without
changing the pipeline boundaries. Approved Apex, Flow, SOQL/SOSL, DML, and
failure details remain typed fields on existing domain events. Timeline entries
carry those typed details and database observations retain explicitly logged
query/source text and aggregation counts. Event-specific payload layouts are
used; missing or malformed fields remain optional and can produce domain
validation issues.

All Milestone 7 details are observed evidence tied to the event's source span.
The milestone does not infer field-level DML changes, call hierarchy, Flow
paths, stack-trace grouping, transaction relationships, or cross-log
correlation. Query text and structured messages may contain sensitive
information, so reports remain unsanitized and raw log lines remain excluded by
default.

## Milestone 1 ingestion contract

The ingestion entry point accepts a local path or an object with a callable
`.read()` method. File-like inputs may return only `bytes` or `str`. An explicit
filename takes precedence over a file-like object's `.name` attribute and is
required when neither provides a usable filename. Only `.log` and `.txt`
extensions are supported, case-insensitively, and extension validation occurs
before content is read.

Seekable file-like inputs are read from the beginning and restored to their
original cursor position where practical. Non-seekable inputs are read from
their current position. Ingestion reads content into memory and does not create
permanent storage.

For byte content, decoding precedence is explicit encoding, UTF-32 BOM, UTF-8
BOM, UTF-16 BOM, strict UTF-8, and strict Windows-1252 fallback. Decoding never
silently replaces invalid bytes. Text streams are already decoded, so their
original byte size is reported as unknown when it cannot be determined
reliably.

The output consists of an `IngestedLog` dataclass containing the original
decoded `content`, ordered `lines` with line endings retained, and `LogMetadata`
for filename, byte size where available, and encoding.

## Milestone 2 parsing contract

`parse_log(log: IngestedLog) -> ParsedTrace` consumes the existing ingestion
output and never reads files directly. Each physical source line becomes one
`TraceRecord` with a 1-based source line number and exact `raw_text`. The parser
guarantees that concatenating all record raw text reproduces the original
`log.content` exactly.

Records are classified as `RECOGNIZED`, `UNKNOWN_EVENT`, `MALFORMED`, or
`UNSTRUCTURED`. Recognized events come from a small additive registry covering
execution lifecycle, code units, Apex methods, Flow, database operations,
exceptions, governor limits, user context, and platform-event boundaries.
Unknown event identifiers and malformed event-like lines receive non-fatal
diagnostics. Ordinary headers and blank lines remain unstructured without
unnecessary diagnostics.

The parser extracts the original timestamp text, a local wall-clock `time` when
valid, and optional elapsed nanoseconds. It does not invent dates or time zones
and does not infer causality, transactions, or execution relationships.

Unprefixed lines are preserved as separate records. The parser does not
speculatively attach stack traces or continuation lines to preceding events.

## Milestone 8A Event Monitoring CSV contract

`ingest_csv()` produces an `IngestedCsv`, and
`parse_csv(source, source_id=..., manifest=None) -> ParsedCsv` consumes it
without reading files. CSV models live in `models/event_monitoring_csv.py` and
are independent of the debug-log parser and domain event models.

Decoding is strict UTF-8 unless the caller names an encoding. The parser uses
the standard-library `csv.reader` in strict mode, retains every data record with
its fields in original positions, and records 1-based record numbers and
physical line spans. Source text is stored once and resolved on demand with
`record_text()`. Row-width mismatches are warnings; malformed quoting and
unusable headers raise typed errors carrying structured diagnostics, with no
partial result. Declared field types are metadata only.

See `docs/decisions/0007-event-monitoring-csv-contract.md` for the full
contract and its limitations.

## Milestone 8B-1 ApexExecution interpretation

`interpret_event_log(parsed: ParsedCsv) -> InterpretedEventLog` consumes the
Milestone 8A parser output without changing it. It keeps one entry per CSV
record with the raw fields and evidence, converts values only by explicit rules,
and reports interpretation issues separately from parser diagnostics. It does
not correlate records or files.

Source values are excluded from the `repr` of these models and from issue
messages. See `docs/decisions/0008-apex-execution-contract.md` for the full
contract and its limitations.

## Milestone 8B-2 QueuedExecution interpretation

`interpret_queued_execution_log(parsed: ParsedCsv) -> InterpretedEventLog` is a
second entry point beside `interpret_event_log()`. Both use one private core for
column matching, routing, conversion, and issues; each supplies a fixed
definition with its `EVENT_TYPE`, columns, disposition, and event builder. The
caller chooses the entry point.

`InterpretedEventLog.target_event_type` records that choice, and `EventRecord`
rejects a disposition that does not match its event. No outcome, job kind, or
timing unit is derived.

See `docs/decisions/0009-queued-execution-contract.md` for the full contract and
its limitations.

## Milestone 9 debug-log governor-limit blocks

The parser also recognizes `CUMULATIVE_LIMIT_USAGE` and
`CUMULATIVE_LIMIT_USAGE_END`, and still keeps one record per line.
`interpret_trace()` gives the measurement lines immediately following a
`LIMIT_USAGE_FOR_NS` header that header's namespace. Each becomes a
`LimitMeasurement` on the line's own interpretation entry, not a domain event.
`summarize_limit_usage()` reports them beside inline metrics, and diagnostics
apply the existing threshold to both.

See `docs/decisions/0010-debug-log-governor-limit-blocks.md` for the grammar,
the association rule, and its limitations.

## Milestone 10 numeric parsing bounds

Elapsed times and limit values are converted to integers only when they are at
most 18 ASCII digits. Any other value is left unknown in its own position, with
`INVALID_ELAPSED_TIME` from the parser, or `LIMIT_VALUE_TOO_LARGE` or
`NON_ASCII_LIMIT_VALUE` from interpretation, and the rest of the input is still
analyzed. Diagnostic analysis
is unchanged.

See `docs/decisions/0011-numeric-parsing-bounds.md` for the contract and its
limitations.

## Milestone 11 inline limit metric grammar

Inline limit metrics are read by a strict `name: used out of limit` grammar.
Text that does not fit is reported, not stripped. Informational issues no longer
make an event incomplete, and a bare `TESTING_LIMITS` marker is complete.
Measurement lines are unchanged.

See `docs/decisions/0012-inline-limit-metric-grammar.md` for the grammar, issue
codes, and limitations.
