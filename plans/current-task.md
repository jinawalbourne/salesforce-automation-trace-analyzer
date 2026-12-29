# Current Task

## Status

Milestone 5: Reporting is implemented and ready for review.

Milestones 0, 1, 2, 3, and 4 are complete. Milestone 6 is the next planned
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

### Milestone 4: Diagnostic Analysis

Implemented `diagnose_traces()`, typed finding codes, evidence-backed findings,
parser diagnostic and domain validation findings, explicit exception and Flow
failure findings, inferred high-governor-limit threshold findings, and
deterministic source and line ordering.

## Milestone 5: Reporting

### Objective

Compose existing Milestone 3 summaries and Milestone 4 findings into useful,
deterministic, evidence-preserving reports without adding diagnostic inference
or changing finding semantics.

### Deliverables

- `src/salesforce_automation_trace_analyzer/reporting.py`
- `tests/unit/test_reporting.py`
- `docs/decisions/0004-reporting-contract.md`
- `AnalysisReport` in `models/results.py`
- Updated reporting documentation

### Implemented contracts

- `build_report()` composes all six analysis summaries and the exact tuple from
  `diagnose_traces()` while preserving caller source order.
- `report_to_dict()` performs explicit dataclass, enum, tuple, optional-value,
  `datetime.time`, and evidence-reference conversion.
- `report_to_json()` emits deterministic sorted-key JSON with Unicode preserved
  and rejects unsupported values rather than coercing them.
- `report_to_markdown()` renders sources, summaries, coverage, findings, and
  per-source timelines with escaped source-derived text and no raw log excerpts
  by default.
- Reports remain local and in memory and are not sanitized or anonymized;
  structured fields and messages may contain sensitive Salesforce information.

### Validation

The complete pytest suite, compile checks, package import checks, and diff
review must pass before this milestone is marked complete by the project owner.

## Handoff to Milestone 6

The future Streamlit UI may consume `AnalysisReport` and the reporting
functions. It should keep report generation local, preserve the existing
evidence references and ordering, and avoid adding causal or transaction-level
claims.
