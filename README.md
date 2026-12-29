# Salesforce Automation Trace Analyzer

An offline-first Python tool for understanding Salesforce automation trace logs.

## Current status

The project is at Milestone 7: Evidence-Rich Synchronous Trace Coverage. The
project can ingest local
`.log` and `.txt` files or compatible file-like inputs and parse Salesforce
debug-log envelopes while preserving source content and line ordering. It can
also interpret parser records into evidence-backed domain events, run
deterministic summaries, produce structured diagnostic findings, and compose
deterministic JSON-compatible and Markdown reports. It also preserves richer
explicitly logged Apex, Flow, SOQL/SOSL, DML, and failure details through
reports and the local Streamlit interface without moving domain logic into the
UI.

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
- Evidence-rich synchronous Apex, Flow, SOQL/SOSL, DML, and failure details
- Composed reports that preserve source and finding ordering without raw log
  excerpts by default
- Reports are not sanitized and may contain sensitive structured Salesforce
  information
- Streamlit is a presentation-only optional dependency
- Uploaded logs are processed locally in memory and are not written to disk by
  the application

## Local UI

Install the optional UI dependency and launch the local application with:

```text
./.venv/bin/pip install -e ".[dev,ui]"
./.venv/bin/streamlit run app.py
```

The UI accepts multiple `.log` and `.txt` files, preserves upload order, shows
source-referenced findings and summaries, and provides JSON and Markdown
downloads. Reports are not sanitized or anonymized; review structured fields
and messages before sharing them.

## Development

The project targets Python 3.12 or newer and uses standard `venv` and `pip`.
Core runtime functionality has no third-party dependencies. Streamlit is an
optional UI dependency, and pytest is an optional development dependency,
configured in `pyproject.toml`.

Once the development extra is installed, run the tests with:

```text
python -m pytest
```

See `AGENTS.md` for repository instructions, `docs/architecture.md` for the
architectural boundaries, and `plans/` for milestone tracking and handoffs.
