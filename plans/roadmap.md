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

## Milestone 4: Diagnostic Analysis

Produce deterministic, evidence-backed diagnostic findings from interpreted
trace records without causal, transaction, or cross-log inference.

## Milestone 5: Reporting

Produce structured and human-readable analysis results while keeping reporting
separate from core analysis.

## Milestone 6: Streamlit UI

Add the Streamlit interface after the core ingestion, parsing, analysis, and
reporting behavior is stable and testable.

## Milestone 7: Evidence-Rich Synchronous Trace Coverage

Improve deterministic interpretation and presentation of explicitly logged
synchronous Apex, Flow, SOQL/SOSL, DML, exception, and failure details without
inferring execution relationships or reconstructing transactions.

## Milestone 8A: Generic Event Monitoring CSV Infrastructure

Status: complete.

Add local ingestion and strict, evidence-preserving parsing of CSV content with
optional schema manifests, without Salesforce-specific schemas or
interpretation.

## Milestone 8B: Salesforce Event Monitoring Interpretation

### Milestone 8B-1: ApexExecution Interpretation

Status: complete.

Interpret ApexExecution records on top of the generic CSV layer, preserving raw
values and evidence, without correlation, reporting, or UI.

### Milestone 8B-2: QueuedExecution Interpretation

Status: complete.

Interpret QueuedExecution records beside ApexExecution, without outcome or
job-kind inference, correlation, reporting, or UI.

- Schema verified against Salesforce API version 68.0.
- Shared interpreter refactor completed.
- QueuedExecution models completed.
- QueuedExecution interpreter implemented.
- An actual Salesforce export successfully validated: a small Batch Apex sample
  that establishes no execution outcome.
- Documentation completed.

### Later subparts

Not yet defined or approved.

## Milestone 9: Debug-Log Governor-Limit Blocks

Status: complete.

Interpret the governor-limit measurement lines in debug logs and report them with
source evidence, without transaction or causal inference.

## Milestone 10: Numeric Parsing Reliability

Status: complete.

Bound numeric conversion in debug logs so one over-long value cannot stop the
analysis, keeping source evidence and field positions.

## Milestone 11: Inline Limit Metric Parsing Correctness

Status: implementation reviewed and approved.

Read inline limit metrics by a strict grammar, without silently stripping or
shifting values.

## Milestone 12: Findings Triage

Status: implemented, awaiting review.

Present parser diagnostics in groups after other findings, without changing
findings or JSON output.
