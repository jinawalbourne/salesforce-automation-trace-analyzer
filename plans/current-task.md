# Current Task

## Status

Milestone 1: Log Ingestion is in implementation review. The next milestone is
Milestone 2: Trace Parsing.

## Milestone 1: Log Ingestion

### Objective

Implement a reusable, independently testable ingestion module for local
Salesforce `.log` and `.txt` files and compatible file-like inputs.

### Deliverables

- `src/salesforce_automation_trace_analyzer/ingestion.py`
- `tests/unit/test_ingestion.py`
- Updated project instructions, README, architecture documentation, and task
  handoff

### Acceptance criteria

- Accept local `.log` and `.txt` files and compatible file-like inputs.
- Validate extensions before reading content.
- Preserve original decoded content and line ordering.
- Handle explicit encodings, BOMs, UTF-8, and Windows-1252 fallback.
- Report filename, exact byte size where available, and detected encoding.
- Raise typed errors for invalid, unsupported, missing, unreadable, or
  undecodable inputs.
- Avoid Streamlit, networking, databases, AI integration, and Salesforce event
  parsing.
- Pass the complete pytest suite.

### Handoff notes

The ingestion contract is now defined. Milestone 2 should define Salesforce
trace grammar and parsing behavior, including how unknown and malformed lines
are retained with diagnostics.
