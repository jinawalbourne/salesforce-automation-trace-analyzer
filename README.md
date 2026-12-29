# Salesforce Automation Trace Analyzer

An offline-first Python tool for understanding Salesforce automation trace logs.

## Current status

The project is at Milestone 5: Reporting. The project can ingest local
`.log` and `.txt` files or compatible file-like inputs and parse Salesforce
debug-log envelopes while preserving source content and line ordering. It can
also interpret parser records into evidence-backed domain events, run
deterministic summaries, produce structured diagnostic findings, and compose
deterministic JSON-compatible and Markdown reports. Causal analysis and the
Streamlit UI have not yet been implemented.

## Principles

- Local, in-memory processing
- No initial Salesforce API integration
- No external AI APIs or transmission of uploaded logs
- Modular, independently testable components
- Python dataclasses for domain models
- Standard-library-only log ingestion with explicit encoding handling
- Lossless, independently testable trace parsing with typed classifications and
  diagnostics
- Parser-independent domain models with source-line evidence references
- Preserved parser diagnostics separate from domain validation issues
- Deterministic analysis that preserves source order without inferring causality
- Evidence-backed diagnostic findings with explicit observed/inferred status
- Composed reports that preserve source and finding ordering without raw log
  excerpts by default
- Reports are not sanitized and may contain sensitive structured Salesforce
  information
- Streamlit deferred until the UI milestone

## Development

The project targets Python 3.12 or newer and uses standard `venv` and `pip`.
Runtime functionality currently has no third-party dependencies. Pytest is an
optional development dependency configured in `pyproject.toml`.

Once the development extra is installed, run the tests with:

```text
python -m pytest
```

See `AGENTS.md` for repository instructions, `docs/architecture.md` for the
architectural boundaries, and `plans/` for milestone tracking and handoffs.
