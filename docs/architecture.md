# Architecture

## Purpose

The Salesforce Automation Trace Analyzer is an offline-first Python application
that turns local Salesforce automation trace content into structured findings
and human-readable reports.

## Boundaries

The planned core is divided into these boundaries:

- **Ingestion** accepts local `.log` and `.txt` paths or compatible file-like
  inputs and produces an in-memory raw input representation. It does not call
  Salesforce or a network service.
- **Parsing** interprets raw trace content and creates structured domain data.
  Unknown and malformed lines are retained with diagnostics rather than being
  silently discarded.
- **Models** contains dataclasses representing trace data, diagnostics,
  analysis inputs, findings, and results.
- **Analysis** performs independent, deterministic reasoning over domain models.
- **Reporting** converts analysis results into presentation- or export-ready
  structures without owning the analysis logic.
- **UI** will contain the future Streamlit layer and will orchestrate the core;
  Streamlit is intentionally deferred.

## Dependency direction

Core code should not depend on the UI. Presentation code may depend on reporting
and application-facing core behavior, while parsing and analysis should remain
usable directly from tests.

```text
future UI -> reporting -> analysis
                     \-> models
parsing -> models
ingestion -> raw input
```

This diagram describes responsibilities, not an implementation requirement for
specific modules. New boundaries should be introduced only when they contain
real behavior.

## Operating constraints

- Processing is local and in memory.
- There is no initial Salesforce API integration.
- Logs are not sent to external AI services or other remote services.
- There is no database, Docker deployment, or unnecessary infrastructure.
- Runtime dependencies should remain at the Python standard library unless an
  addition is explicitly approved.

## Data-model approach

Python dataclasses are the default representation for domain objects. Models may
use `frozen=True` and `slots=True` when appropriate, but mutability is decided
per model rather than imposed universally.

The input contract is defined in Milestone 1. Detailed parsing behavior,
including diagnostic structure and malformed-line handling, will be defined in
Milestone 2.

## Milestone 1 ingestion contract

The ingestion entry point accepts a local path or an object with a callable
`.read()` method. File-like inputs may return only `bytes` or `str`. An explicit
filename takes precedence over a file-like object's `.name` attribute and is
required when neither provides a usable filename. Only `.log` and `.txt`
extensions are supported, case-insensitively, and extension validation occurs
before content is read.

Seekable file-like inputs are read from the beginning and restored to their
original cursor position where practical. Non-seekable inputs are read from
their current position. Ingestion reads content into memory and does not create
permanent storage.

For byte content, decoding precedence is explicit encoding, UTF-32 BOM, UTF-8
BOM, UTF-16 BOM, strict UTF-8, and strict Windows-1252 fallback. Decoding never
silently replaces invalid bytes. Text streams are already decoded, so their
original byte size is reported as unknown when it cannot be determined
reliably.

The output consists of an `IngestedLog` dataclass containing the original
decoded `content`, ordered `lines` with line endings retained, and `LogMetadata`
for filename, byte size where available, and encoding.
