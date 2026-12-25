# Salesforce Automation Trace Analyzer

## Project context

This repository contains an offline-first Python project for analyzing Salesforce
automation trace logs. The current milestone is Milestone 0: Project Foundation.
See `plans/current-task.md` for the active task and `plans/roadmap.md` for the
planned milestones.

## Scope and constraints

- Process uploaded or local trace content in memory.
- Do not add Salesforce API integration during the initial milestones.
- Do not transmit logs or add external AI API calls.
- Do not add a database, Docker, telemetry, or other infrastructure without
  explicit approval.
- Do not commit real customer logs, credentials, or other sensitive data.
- Use synthetic or sanitized fixtures for tests.

## Architecture

The intended boundaries are ingestion, parsing, models, analysis, reporting,
and a future Streamlit UI. Add a package or module only when it contains real
behavior. Keep domain logic independent of Streamlit and keep dependencies
flowing toward simple domain models rather than toward presentation code.

Use Python dataclasses for domain objects. Prefer `frozen=True` and `slots=True`
when they improve safety and clarity, but do not enforce immutability where it
would make a model less appropriate for its use.

Malformed and unknown input must be retained with diagnostics. It must never be
silently discarded. Detailed parsing behavior is a Milestone 2 decision.

## Development and testing

- Use Python 3.12 or newer.
- Use the standard library for runtime functionality unless a dependency is
  explicitly approved.
- Use `venv` and `pip` for dependency management.
- Use pytest for tests.
- Keep behavior independently testable and deterministic.
- Add or update tests when implementing behavior.
- Do not add placeholder packages or files solely to reserve a future location.

The basic test command is:

```text
python -m pytest
```

## Documentation and handoff

`AGENTS.md` is the canonical shared instruction file for Codex and Claude Code.
Keep it concise and update it when project-wide rules change. Put stable design
context in `docs/architecture.md`, significant decisions in `docs/decisions/`,
and active planning or handoff information in `plans/`.

Before changing files, inspect the Git working tree and preserve unrelated user
changes. Do not commit or push unless explicitly asked.
