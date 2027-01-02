# Salesforce Automation Trace Analyzer

## Project context

This repository contains an offline-first Python project for analyzing Salesforce
automation trace logs. Milestones 0 through 7 and Milestone 8A: Generic Event
Monitoring CSV Infrastructure are complete. Milestone 8B-1: ApexExecution
interpretation is also approved and complete. Milestone 8B-2: QueuedExecution
interpretation is approved and complete too. Milestone 9: debug-log
governor-limit blocks is approved and complete too. Milestone 10: numeric
parsing reliability is approved and complete too. Milestone 11: inline limit
metric parsing correctness is implementation reviewed and approved. Milestone 12:
findings triage is implemented and awaiting implementation review. No later work
is defined or approved.
See `plans/current-task.md` for the active task and `plans/roadmap.md` for the
planned milestones.

## Repository workflow

The repository is the authoritative source for project context and
implementation. Before starting a task:

- Read this file and the relevant project documentation.
- Consult `README.md`, `docs/architecture.md`, `plans/roadmap.md`, and
  `plans/current-task.md` as appropriate.
- Inspect existing source code and tests before proposing or implementing
  changes.
- Never assume implementation details from conversation history alone.
- Do not ask the user to paste files that are already available in the
  repository.

## Scope and constraints

- Process uploaded or local trace content in memory.
- Ingestion accepts local `.log` and `.txt` paths and compatible file-like
  inputs without depending on Streamlit.
- Preserve original decoded content and line ordering during ingestion.
- Implement only explicitly approved task scope. Do not introduce networking,
  Salesforce API integration, external AI services, databases, Docker,
  telemetry, or other infrastructure without explicit approval.
- Do not transmit logs outside the local process.
- Do not commit real customer logs, credentials, or other sensitive data.
- Use synthetic or sanitized fixtures for tests.

## Architecture

The intended boundaries are ingestion, parsing, models, analysis, reporting,
application orchestration, and the implemented Streamlit UI. Add a package or
module only when it contains real
behavior. Keep domain logic independent of Streamlit and keep dependencies
flowing toward simple domain models rather than toward presentation code.

Use Python dataclasses for domain objects. Prefer `frozen=True` and `slots=True`
when they improve safety and clarity, but do not enforce immutability where it
would make a model less appropriate for its use.

Malformed, unknown, and unstructured input must be retained with diagnostics
where appropriate. It must never be silently discarded. Parsing must preserve
the exact source content and physical line order.

Domain models must not depend on parser-specific structures. Interpretation may
adapt parser records into domain events, and analysis must operate on domain
models only. Evidence references contain source identity and line locations,
not duplicated raw text. Every parser record must have one interpretation entry.
Parser diagnostics must remain accessible after interpretation with their code,
message, severity, source identity, and exact source span. Parser diagnostics
describe parsing; domain validation issues describe interpretation-level
incompleteness and are kept separate.
Keep evidence status separate from execution outcome. Milestone 3 deterministic
summary operations use observed evidence only; Milestone 4 diagnostics may use
documented, evidence-backed `INFERRED` classifications such as the
high-governor-limit threshold finding. Do not infer causality,
transactions, parent-child relationships, chronology across sources, or event
durations by pairing begin/end records or timestamps.

Diagnostic findings must retain source evidence and use `INFERRED` only for
explicitly documented threshold-based classifications. Do not deduplicate
distinct source observations by content. Presentation may group parser
diagnostics as `docs/decisions/0013-findings-triage.md` describes; the findings
themselves are never merged.

Reporting composes existing summaries and findings without adding diagnostic
inference, changing finding semantics, or creating raw-log excerpts by
default. Reports may contain sensitive Salesforce information in structured
fields and messages; they are not sanitized or anonymized.

The Streamlit application is a presentation layer only. Keep the core modules
independent of Streamlit, call the existing ingestion, parsing, interpretation,
analysis, diagnostic, and reporting APIs, and do not duplicate domain logic in
the UI. Process uploads locally in memory, do not write them to disk, do not
cache raw uploads, and do not display raw log lines by default. Preserve source
IDs, source order, evidence references, and the existing prohibition on causal,
transaction, parent-child, and cross-log chronology inference.

Ingestion validates supported extensions before reading content, handles encoding
fallbacks explicitly, and raises typed errors for invalid, missing, unreadable,
or undecodable inputs.

Event Monitoring CSV ingestion and parsing are a separate, schema-neutral
pipeline for `.csv` input with their own contract in
`docs/decisions/0007-event-monitoring-csv-contract.md`. It stays
schema-neutral: Salesforce-specific interpretation builds on it in separate
modules.

ApexExecution and QueuedExecution are the only approved Salesforce CSV schemas,
with their contracts in `docs/decisions/0008-apex-execution-contract.md` and
`docs/decisions/0009-queued-execution-contract.md`. Do not add other
Salesforce-specific schemas or interpretation, or CSV reporting or UI, without
explicit approval. The caller chooses the interpreter; do not detect the event
type, or infer an outcome, job kind, or timing unit. Keep source values out of
interpretation `repr` output and messages, and do not log raw CSV parser
objects.

Milestone 7 may extend the approved synchronous Apex, Flow, SOQL/SOSL, DML, and
failure detail models. Extracted fields must be directly present in the source,
remain optional when absent, retain the event evidence reference, and use
observed status. Do not infer field updates, call hierarchy, Flow paths,
transactions, or relationships from timestamps or proximity. Query text and
structured messages may be sensitive and must continue to be rendered safely.

The only exception to the proximity rule is debug-log governor-limit
measurement association, defined in
`docs/decisions/0010-debug-log-governor-limit-blocks.md`. Measurement lines
immediately following a `LIMIT_USAGE_FOR_NS` header with a valid namespace take
that namespace, as the log layout documents. The block ends at the first other
record. This implies no causality, execution order, or transaction, and must not
be extended to other lines or events.

## Development and testing

- Use Python 3.12 or newer.
- Use the standard library for runtime functionality unless a dependency is
  explicitly approved.
- Use `venv` and `pip` for dependency management.
- Use pytest for tests.
- Keep behavior independently testable and deterministic.
- Add or update tests when implementing behavior.
- Do not add placeholder packages or files solely to reserve a future location.

For tasks requiring architectural decisions, present a plan before modifying
files and wait for approval when planning or approval is requested. After
approval, make focused changes, run the complete pytest suite, run relevant
package/import and other appropriate checks, and review the final diff for
unintended changes, unnecessary complexity, and consistency with project
conventions.

The basic test command is:

```text
python -m pytest
```

## Documentation and handoff

`AGENTS.md` is the canonical shared instruction file for Codex and Claude Code.
Keep it concise and update it when project-wide rules change. Put stable design
context in `docs/architecture.md`, significant decisions in `docs/decisions/`,
and active planning or handoff information in `plans/`.

Keep documentation consistent with the actual implementation. Update
`plans/current-task.md` when milestone status or handoff information changes.
Do not mark a milestone complete until its acceptance criteria and validation
have passed. Do not modify `plans/roadmap.md` unless the roadmap genuinely
needs correction.

Keep these instructions tool-agnostic so both Codex and Claude Code can follow
them. Do not create a separate `CLAUDE.md` unless explicitly requested.

Before changing files, inspect the Git working tree and preserve unrelated user
changes. Never commit, push, or change branches unless explicitly instructed.
Leave changes available for user review and report the exact files changed,
tests and checks performed, results, and outstanding limitations.
