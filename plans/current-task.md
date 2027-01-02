# Current Task

## Status

Milestones 0, 1, 2, 3, 4, 5, 6, 7, 8A, 8B-1, 8B-2, 9, 10, and 11 are complete.

Milestone 12: findings triage is implemented and awaiting implementation review.
No later work is defined or approved.

## Completed milestones

### Milestone 0: Project Foundation

Established the repository structure, project metadata, shared agent guidance,
architecture documentation, and test configuration.

### Milestone 1: Input Contract and Ingestion

Implemented local, in-memory ingestion for `.log` and `.txt` paths and
file-like inputs with explicit encoding handling, metadata, and typed errors.

### Milestone 2: Trace Parsing

Implemented lossless parsing from `IngestedLog` to `ParsedTrace`, including
recognized, unknown, malformed, and unstructured records; source locations;
timestamps; raw payload preservation; and non-fatal diagnostics.

### Milestone 3: Domain Models and Analysis

Implemented parser-independent domain models, source-line evidence references,
diagnostic preservation, complete record accountability, duplicate source ID
validation, immutable result models, and six deterministic analysis operations.

### Milestone 4: Diagnostic Analysis

Implemented `diagnose_traces()`, typed finding codes, evidence-backed findings,
parser diagnostic and domain validation findings, explicit exception and Flow
failure findings, inferred high-governor-limit threshold findings, and
deterministic source and line ordering.

### Milestone 5: Reporting

Implemented `AnalysisReport`, deterministic report composition, explicit JSON
serialization, Markdown rendering, evidence preservation, and privacy-aware
omission of raw log excerpts by default.

## Milestone 6: Streamlit UI

### Objective

Provide a simple local interface for uploading multiple Salesforce trace files,
reviewing the existing report, inspecting evidence-backed findings, and
exporting JSON or Markdown without moving analysis or reporting logic into the
presentation layer.

### Deliverables

- `app.py`
- `src/salesforce_automation_trace_analyzer/application.py`
- `tests/unit/test_application.py`
- `tests/ui/test_app.py`
- `.streamlit/config.toml`
- `docs/decisions/0005-streamlit-ui-contract.md`
- Optional `ui` dependency in `pyproject.toml`
- Updated project documentation

### Implemented contracts

- `analyze_sources()` runs ingestion, parsing, interpretation, and reporting
  for caller-identified sources.
- Streamlit assigns ordinal source IDs (`upload-1`, `upload-2`, and so on) and
  preserves upload order. Duplicate filenames remain distinct.
- Invalid batches do not produce partial reports; typed errors are surfaced
  with source context and previous results are cleared.
- Session state retains only the completed `AnalysisReport` and necessary UI
  error state; raw uploads are not placed in application state or cached.
- The UI renders source-derived values as plain text and does not display raw
  log lines or payload excerpts by default.
- JSON and Markdown downloads delegate to the existing reporting exporters.
- Streamlit usage telemetry is disabled in project configuration.

### Validation

Approved by the project owner and complete.

## Milestone 7: Evidence-Rich Synchronous Trace Coverage

### Objective

Expose more explicitly logged synchronous Apex, Flow, SOQL/SOSL, DML, and
failure details while preserving the existing evidence and non-inference
contracts.

### Deliverables

- Event-specific interpretation for the approved Apex and Flow additions.
- Typed Apex, Flow, database, and timeline detail preservation.
- Query/source and aggregation preservation in database summaries.
- `tests/fixtures/salesforce/synchronous_automation_details.log`.
- ADR 0006 and updated project documentation.

### Implemented contracts

- Structured details retain the event's exact source identity and line span.
- Missing or malformed fields remain optional and can produce validation issues.
- Reports and the UI expose structured details using existing exporters and
  plain-text rendering.
- No raw log excerpts, field-level DML reconstruction, stack-trace grouping,
  causal inference, transaction reconstruction, or cross-log correlation was
  added.

### Validation

Approved by the project owner and complete. The work is committed and pushed.

## Milestone 8A: Generic Event Monitoring CSV Infrastructure

### Objective

Provide schema-neutral, local CSV ingestion and parsing as a base for later
Event Monitoring work.

### Deliverables

- `src/salesforce_automation_trace_analyzer/event_monitoring_csv_ingestion.py`
- `src/salesforce_automation_trace_analyzer/event_monitoring_csv_parsing.py`
- `src/salesforce_automation_trace_analyzer/models/event_monitoring_csv.py`
- `tests/unit/test_event_monitoring_csv_ingestion.py`
- `tests/unit/test_event_monitoring_csv_parsing.py`
- Synthetic fixtures under `tests/fixtures/csv/`
- ADR 0007 and updated project documentation.

### Implemented contracts

- Strict UTF-8 or caller-named decoding with original newlines preserved.
- Strict `csv.reader` parsing with record numbers and physical line spans.
- Row-width mismatches retained with diagnostics; malformed quoting and
  unusable headers raise typed errors without partial results.
- Seekable inputs that cannot be rewound or restored are rejected, diagnostics
  carry the source ID, and parsing errors survive copying and pickling.
- Optional manifests for required, optional, additional, and ordered columns.
  Field types are metadata only.
- No Salesforce-specific schema, interpretation, reporting, or UI. Existing
  M0-M7 modules are unchanged. The only change to an existing test is a longer
  `AppTest` timeout in `tests/ui/test_app.py`.

### Known limitations

- The `csv` field-size limit of 131,072 characters is unchanged; whether real
  exports exceed it is unverified (ADR 0007).
- Memory use can substantially exceed file size; measured only on synthetic
  files (ADR 0007).
- UTF-16 input without a byte-order mark can decode as UTF-8 without an error.

### Validation

Approved by the project owner and complete.

## Milestone 8B-1: ApexExecution Interpretation

### Objective

Interpret ApexExecution Event Monitoring records on top of Milestone 8A, keeping
raw values and source evidence.

### Deliverables

- `src/salesforce_automation_trace_analyzer/event_monitoring_schemas.py`
- `src/salesforce_automation_trace_analyzer/event_monitoring_interpretation.py`
- `src/salesforce_automation_trace_analyzer/models/event_monitoring.py`
- `tests/unit/test_event_monitoring_schemas.py`
- `tests/unit/test_event_monitoring_interpretation.py`
- Invented fixtures under `tests/fixtures/csv/apex_execution/`
- ADR 0008 and updated project documentation.

### Known limitations

- Value forms were observed in one small export; the second export found in the
  org has not been profiled.
- No Boolean literal for true is known, so only `0` is accepted.
- The meaning of `QUIDDITY` `P` before API version 63.0 is not recorded.
- QueuedExecution was out of scope; Milestone 8B-2 covers it.
- `repr` of the Milestone 8A objects shows raw values.
- Interpretation can add substantial memory on top of the parsed result
  (ADR 0008).
- `.gitignore` does not exclude `*.csv`; keep real exports outside the
  repository.

### Validation

Approved by the project owner and complete.

## Milestone 8B-2: QueuedExecution Interpretation

### Objective

Interpret QueuedExecution Event Monitoring records beside ApexExecution, keeping
raw values and source evidence and deriving no outcome or job kind.

### Deliverables

- QueuedExecution schema, model, and `interpret_queued_execution_log()` in the
  Milestone 8B-1 modules, which now share one private interpretation core.
- `tests/unit/test_queued_execution_models.py`
- `tests/unit/test_queued_execution_interpretation.py`
- Added tests in `tests/unit/test_event_monitoring_schemas.py`.
- Invented fixtures under `tests/fixtures/csv/queued_execution/`
- ADR 0009 and updated project documentation.

### Known limitations

- Verified against Salesforce API version 68.0. The initial sample contains
  three records from a Batch Apex probe, with `REQUEST_STATUS` blank. It
  establishes no execution outcome and does not cover failures, Queueable or
  Future jobs.
- The unit of `DB_TOTAL_TIME` is not verified.
- Five columns were blank in the sample and have never been observed with a
  value (ADR 0009).
- The inherited Milestone 8A and 8B-1 limitations above still apply.

### Validation

One real export, kept outside the repository, was interpreted without issues
(ADR 0009). Approved by the project owner and complete.

## Milestone 9: Debug-Log Governor-Limit Blocks

### Objective

Read the measurement lines under `LIMIT_USAGE_FOR_NS` in debug logs, keep their
source evidence, and report them beside inline limit metrics.

### Deliverables

- Marker registration, block interpretation, and the model, analysis, report,
  and UI changes in ADR 0010.
- `tests/unit/test_limit_block_interpretation.py`
- `tests/unit/test_limit_block_reporting.py`
- Added tests in `tests/ui/test_app.py`.
- Invented fixture `tests/fixtures/salesforce/governor_limit_blocks.log`, with
  its `.gitignore` exception.
- ADR 0010 and updated project documentation.

### Known limitations

- The layout was observed in two Execute Anonymous logs, each with one
  default-namespace block (ADR 0010).
- A blank or unrecognized line ends a block, and a blank line gives no warning.
- Other unregistered events still produce unknown-event diagnostics, which can
  far outnumber limit findings. Reducing them is outside Milestone 9.
- Inline limit metrics were previously converted without a bound. A number over
  4,300 digits raised `ValueError`, and a far smaller one could raise
  `OverflowError` in the threshold calculation; either aborted the analysis.
  This predated Milestone 9. Milestone 10 (ADR 0011) fixed it.

### Validation

Approved by the project owner and complete.

## Milestone 10: Numeric Parsing Reliability

### Objective

Keep one over-long number in a debug log from stopping the analysis.

### Deliverables

- One 18 ASCII digit bound for elapsed times, inline limit values, and
  measurement lines, with `INVALID_ELAPSED_TIME`, `LIMIT_VALUE_TOO_LARGE`, and
  `NON_ASCII_LIMIT_VALUE`.
- `tests/unit/test_numeric_parsing_bounds.py`
- An added test in `tests/ui/test_app.py`.
- ADR 0011 and updated project documentation.

### Known limitations

- `diagnostics.py` is deliberately unchanged; hand-built models with huge
  values can still overflow (ADR 0011).

### Validation

Approved by the project owner and complete.

## Milestone 11: Inline Limit Metric Parsing Correctness

### Objective

Read inline limit metrics only when their text states the values, and report the
rest.

### Deliverables

- The grammar and issue codes in ADR 0012.
- `TESTING_LIMITS` treated as a marker that needs no payload.
- `tests/unit/test_inline_limit_grammar.py`
- Two updated assertions, and test names, in
  `tests/unit/test_numeric_parsing_bounds.py`.
- ADR 0012 and updated project documentation.

### Known limitations

- The limitations in ADR 0012 apply.

### Validation

Implementation reviewed and approved by the project owner.

## Milestone 12: Findings Triage

### Objective

Keep exceptions, failures, and limit findings visible in Markdown and the UI,
with every parser diagnostic still traceable.

### Deliverables

- `DiagnosticGroup`, `group_parser_diagnostics()`, and
  `evidence_line_labels()`.
- Grouped parser diagnostics in Markdown and the UI.
- `tests/unit/test_findings_triage.py` and added tests in `tests/ui/test_app.py`.
- ADR 0013, the ADR 0004 amendment, and updated project documentation.

### Known limitations

- The limitations in ADR 0013 apply. Findings other than parser diagnostics,
  including those for malformed lines, are still listed one by one.

### Validation

Awaiting implementation review.

## Separate open issues

Not yet approved for work.

- `FLOW_ELEMENT_LIMIT_USAGE` sentence-style usage is not read.
- `FLOW_BULK_ELEMENT_LIMIT_USAGE` and `LIMIT_USAGE` are not registered events.

## Handoff

Future work should preserve the core/UI boundary, local processing, source
evidence, and the prohibition on unsupported causal or transaction-level
claims.
