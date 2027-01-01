# Salesforce Automation Trace Analyzer

An offline-first Python tool for understanding Salesforce automation trace logs.

## Current status

Milestones 0 through 7 and Milestone 8A: Generic Event Monitoring CSV
Infrastructure are complete. The project can ingest local
`.log` and `.txt` files or compatible file-like inputs and parse Salesforce
debug-log envelopes while preserving source content and line ordering. It can
also interpret parser records into evidence-backed domain events, run
deterministic summaries, produce structured diagnostic findings, and compose
deterministic JSON-compatible and Markdown reports. It also preserves richer
explicitly logged Apex, Flow, SOQL/SOSL, DML, and failure details through
reports and the local Streamlit interface without moving domain logic into the
UI.

Milestone 8A adds generic CSV infrastructure for Event Monitoring data: local
ingestion and strict, evidence-preserving parsing. Milestone 8B-1, also
complete, adds interpretation of ApexExecution records. Milestone 8B-2, also
complete, adds interpretation of QueuedExecution records. These are library
APIs only and are not connected to analysis, reporting, or the UI.

Milestone 9, also complete, reads multiline governor-limit
blocks in debug logs, so their usage appears in findings, reports, and the UI.
Reports and the UI also show the namespace. See
`docs/decisions/0010-debug-log-governor-limit-blocks.md` for the layout it reads
and its limits.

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

## Event Monitoring CSV parsing

```python
from salesforce_automation_trace_analyzer.event_monitoring_csv_ingestion import (
    ingest_csv,
)
from salesforce_automation_trace_analyzer.event_monitoring_csv_parsing import (
    parse_csv,
    record_text,
)

parsed = parse_csv(ingest_csv("export.csv"), source_id="csv-1")
for record in parsed.records:
    print(record.evidence.record_number, len(record.fields))
    original_text = record_text(parsed, record.evidence)
```

Input must be UTF-8 unless another `encoding` is passed to `ingest_csv()`. An
optional `CsvSchemaManifest` checks the header. This layer applies no
Salesforce-specific schema or type conversion. See
`docs/decisions/0007-event-monitoring-csv-contract.md` for the contract.

### ApexExecution interpretation

```python
from salesforce_automation_trace_analyzer.event_monitoring_interpretation import (
    interpret_event_log,
)

log = interpret_event_log(parsed)
for record in log.records:
    if record.event is not None:
        print(record.evidence.record_number, record.event.quiddity)
for issue in log.issues:
    print(issue.code.value, issue.message)
```

Only records whose `EVENT_TYPE` is `ApexExecution` become events. Raw values are
kept beside the converted ones, and invalid values are reported instead of
dropped. Do not print or log `ParsedCsv`: unlike the interpreted objects, its
`repr` shows raw values. See
`docs/decisions/0008-apex-execution-contract.md` for the contract.

### QueuedExecution interpretation

```python
from salesforce_automation_trace_analyzer.event_monitoring_interpretation import (
    interpret_queued_execution_log,
)

queued = parse_csv(ingest_csv("queued_export.csv"), source_id="csv-2")
log = interpret_queued_execution_log(queued)
for record in log.records:
    print(record.evidence.record_number, record.disposition.value)
for issue in log.issues:
    print(issue.code.value, issue.message)
```

You choose the interpreter; the event type is not detected from the file. No
outcome or job kind is derived, and times are not converted to a unit. See
`docs/decisions/0009-queued-execution-contract.md` for the contract and the
limited evidence behind it.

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
