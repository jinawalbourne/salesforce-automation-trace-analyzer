# Roadmap

## Milestone 0: Project Foundation

Establish the repository structure, project metadata, shared agent guidance,
architecture documentation, and test configuration without implementing
application behavior.

## Milestone 1: Input Contract and Ingestion

Define the accepted input forms and implement local, in-memory ingestion with
clear validation and diagnostics.

## Milestone 2: Trace Parsing

Define the trace grammar and parsing behavior. Preserve unknown and malformed
lines with diagnostics instead of silently dropping them.

## Milestone 3: Domain Models and Analysis

Formalize the trace/event dataclasses and implement independently testable
analysis operations.

## Milestone 4: Reporting

Produce structured and human-readable analysis results while keeping reporting
separate from core analysis.

## Milestone 5: Streamlit UI

Add the Streamlit interface after the core ingestion, parsing, analysis, and
reporting behavior is stable and testable.
