# Current Task

## Status

Milestone 2: Trace Parsing is in implementation review. The next milestone is
Milestone 3: Domain Models and Analysis.

## Milestone 2: Trace Parsing

### Objective

Implement a reusable, independently testable parser that consumes `IngestedLog`
and produces lossless structured Salesforce trace records.

### Deliverables

- `src/salesforce_automation_trace_analyzer/parsing.py`
- `tests/unit/test_parsing.py`
- Synthetic fixtures under `tests/fixtures/salesforce/`
- `docs/decisions/0001-trace-parser-contract.md`
- Updated project instructions, README, architecture documentation, and task
  handoff

### Acceptance criteria

- Consume `IngestedLog` without independently reading files.
- Preserve every source character exactly once in `TraceRecord.raw_text`.
- Preserve 1-based source line numbers and original record ordering.
- Classify recognized, unknown, malformed, and unstructured content.
- Extract event identifiers, raw payloads, timestamps, and elapsed nanoseconds
  where valid.
- Retain partial information and attach non-fatal diagnostics for malformed
  event-like content.
- Avoid speculative multiline grouping and all causal or transaction analysis.
- Avoid Streamlit, networking, databases, AI integration, and Salesforce API
  integration.
- Pass the complete pytest suite and relevant import checks.

### Handoff notes

The parsing contract is defined in `docs/decisions/0001-trace-parser-contract.md`.
Milestone 3 should formalize the domain model and begin independent analysis
over parsed records without changing the parser's lossless evidence contract.
