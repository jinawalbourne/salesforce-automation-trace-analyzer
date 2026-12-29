# ADR 0005: Streamlit UI Contract

## Status

Accepted for Milestone 6 implementation.

## Context

Milestones 1–5 provide a complete local pipeline from log ingestion through
deterministic reports. The project needs a small local interface without moving
domain logic into presentation code or introducing persistence and external
integrations.

## Decision

Add a root-level `app.py` Streamlit entrypoint and a Streamlit-independent
`application.py` orchestration module exposing:

```python
analyze_sources(
    sources: Sequence[tuple[str, LogSource]],
    *,
    limit_threshold: float = 0.80,
) -> AnalysisReport
```

The orchestration function delegates to the existing ingestion, parsing,
interpretation, and reporting APIs. It does not duplicate analysis,
diagnostics, or serialization logic.

The UI assigns ordinal source IDs in upload order (`upload-1`, `upload-2`, ...)
and retains the actual filename as source metadata. Duplicate filenames are
allowed because source IDs are distinct. Duplicate explicit source IDs remain
subject to the existing report validation.

If any source fails ingestion or processing, the UI clears any previous report,
shows the source-contextualized typed error, and produces no partial report.
Error details, including source IDs and filenames, are rendered as plain text;
only a static error heading is passed to a Markdown-capable status component.

The UI selection signature includes the threshold and a deterministic SHA-256
digest of each uploaded file's content in upload order. The digest is used only
for invalidation and raw content is not stored in application session state.
Changing the threshold, replacing same-named content, or reordering uploads
clears the previous report until the current selection is analyzed.

Only the completed `AnalysisReport` and necessary error state are stored in
Streamlit session state. Raw uploads are not separately persisted or cached by
the application, and uploads are not written to disk.

The UI renders existing report values as plain text, preserves source and
physical line ordering, keeps timelines grouped by source, and delegates JSON
and Markdown downloads to the existing reporting functions. Raw log lines and
payload excerpts are not displayed by default.

Streamlit is an optional UI dependency rather than a core runtime dependency.
Project configuration disables Streamlit usage telemetry. The application
does not add Salesforce API integration, external AI services, authentication,
cloud deployment, persistence, causal analysis, transaction reconstruction, or
cross-log chronology.

## Consequences

The core package remains usable and independently testable without importing
Streamlit. The UI is intentionally a thin local presentation layer. Session
state makes completed reports survive Streamlit reruns, but it is not a
persistence mechanism. Reports may contain sensitive structured Salesforce
fields and messages and are not sanitized or anonymized.
