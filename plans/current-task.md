# Current Task

## Status

Milestone 4: Diagnostic Analysis is implemented and ready for review.

Milestones 0, 1, 2, and 3 are complete. Milestone 5 is the next planned
milestone.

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

## Milestone 4: Diagnostic Analysis

### Objective

Produce structured, evidence-backed diagnostic findings from interpreted traces
without causal, transaction, parent-child, event-pairing, or cross-log
inference.

### Deliverables

- `src/salesforce_automation_trace_analyzer/diagnostics.py`
- `tests/unit/test_diagnostics.py`
- `docs/decisions/0003-diagnostic-analysis-contract.md`
- Updated finding model and project documentation

### Implemented contracts

- `diagnose_traces()` returns a tuple of `AnalysisFinding` objects.
- Findings have machine-readable `FindingCode` values.
- Parser diagnostics and domain validation issues are emitted exactly once and
  remain distinct.
- Explicit exceptions, fatal errors, and Flow element failures retain their
  evidence-backed observed semantics.
- High governor-limit findings use valid explicit metrics, a configurable
  inclusive threshold from 0.0 through 1.0, and `EvidenceStatus.INFERRED`.
- Findings preserve caller source order, physical line order, and same-line
  priority without broad content-based deduplication.
- Platform-event-specific findings remain deferred.

### Validation

The complete pytest suite, compile checks, package import checks, and diff
review must pass before this milestone is marked complete by the project owner.

## Handoff to Milestone 5

Reporting may consume diagnostic findings and resolve their `EvidenceRef`
values through retained `ParsedTrace` objects or an equivalent source registry.
Reporting should not add causal claims or change the lossless parser contract.
