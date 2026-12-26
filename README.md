# Salesforce Automation Trace Analyzer

An offline-first Python tool for understanding Salesforce automation trace logs.

## Current status

The project is at Milestone 2: Trace Parsing. The project can ingest local
`.log` and `.txt` files or compatible file-like inputs and parse Salesforce
debug-log envelopes while preserving source content and line ordering. Causal
analysis, diagnostic findings, and the Streamlit UI have not yet been
implemented.

## Principles

- Local, in-memory processing
- No initial Salesforce API integration
- No external AI APIs or transmission of uploaded logs
- Modular, independently testable components
- Python dataclasses for domain models
- Standard-library-only log ingestion with explicit encoding handling
- Lossless, independently testable trace parsing with typed classifications and
  diagnostics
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
