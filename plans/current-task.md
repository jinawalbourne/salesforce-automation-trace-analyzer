# Current Task

## Status

Milestone 7: Evidence-Rich Synchronous Trace Coverage is implemented and ready
for review.

Milestones 0, 1, 2, 3, 4, 5, and 6 are complete.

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

The complete pytest suite, UI smoke tests with the optional dependency,
compile checks, package import checks, diff review, and a local Streamlit launch
check must pass before this milestone is marked complete by the project owner.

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

The complete pytest suite, UI tests, compile checks, package import checks, and
diff review must pass before this milestone is marked complete by the project
owner.

## Handoff

Future work should preserve the core/UI boundary, local processing, source
evidence, and the prohibition on unsupported causal or transaction-level
claims.
