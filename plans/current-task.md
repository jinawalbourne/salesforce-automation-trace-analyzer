# Current Task

## Status

Milestone 3: Domain Models and Analysis is implemented and ready for review.

Milestones 0, 1, and 2 are complete. Milestone 4 is the next planned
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

## Milestone 3: Domain Models and Analysis

### Objective

Provide parser-independent domain models and a small deterministic analysis
foundation while preserving complete parser-record accountability and raw
evidence resolution through source references.

### Deliverables

- `src/salesforce_automation_trace_analyzer/models/`
- `src/salesforce_automation_trace_analyzer/interpretation.py`
- `src/salesforce_automation_trace_analyzer/analysis.py`
- `tests/unit/test_models.py`
- `tests/unit/test_interpretation.py`
- `tests/unit/test_analysis.py`
- `docs/decisions/0002-domain-model-and-analysis-contract.md`

### Implemented contracts

- `interpret_trace(parsed, source=...)` creates exactly one interpretation
  entry per parser record.
- Domain models use caller-supplied source IDs and line-based evidence refs;
  raw source text remains in the parsed source.
- Evidence status is separate from execution outcome.
- Six deterministic operations summarize counts, timelines, failures, database
  operations, limit usage, and execution context.
- Analysis preserves caller source order and physical record order, rejects
  duplicate source IDs, and does not infer causality, chronology across logs,
  transactions, parent-child relationships, or durations.

### Validation

The complete pytest suite and package compilation checks must pass before this
milestone is marked complete by the project owner.

## Handoff to Milestone 4

Reporting may resolve `EvidenceRef` values through the retained `ParsedTrace`
objects or an equivalent source registry. Reporting should not add causal
claims or change the parser's lossless contract.
