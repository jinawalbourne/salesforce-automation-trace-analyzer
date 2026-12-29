# ADR 0006: Evidence-Rich Synchronous Trace Contract

## Status

Accepted and implemented for Milestone 7.

## Context

Milestones 1–6 provide lossless parsing, parser-independent domain events,
deterministic analysis, evidence-backed findings, reports, and a local UI. The
existing event registry recognizes several Apex, Flow, database, and failure
events, but the interpretation and presentation layers expose only a subset of
their explicitly logged details.

## Decision

Milestone 7 improves deterministic interpretation of approved synchronous event
types without adding execution relationships or new inference.

The parser registry includes the approved Flow interview-creation events and
system constructor events. Existing Apex, Flow, SOQL/SOSL, DML, exception, and
failure events retain their one-record-per-physical-line and lossless parsing
contracts.

Existing domain detail models are extended rather than replaced:

- `ApexDetails` preserves code-unit name, type reference, class ID, method or
  constructor signature, and source line where explicitly present.
- `FlowDetails` preserves interview, Flow, element, error, organization,
  definition, and version identifiers where explicitly present.
- `DatabaseOperationDetails` preserves query/source text, aggregation count,
  operation, object type, rows, and explicit duration where explicitly present.
- `TimelineEntry` carries the existing typed `EventDetails` value.
- `DatabaseOperationObservation` carries query/source text and aggregation
  count instead of discarding them.

Payload interpretation is event-specific. Missing or malformed fields remain
`None` and may produce domain validation issues. All extracted details are
`OBSERVED` and inherit the event's exact `EvidenceRef`.

Reports and the Streamlit UI expose structured details using the existing JSON,
Markdown, and plain-text rendering paths. Raw log lines and arbitrary raw
payload excerpts remain excluded by default.

## Limitations

This milestone does not:

- infer method or Flow call hierarchies;
- pair begin/end records or calculate timestamp-derived durations;
- reconstruct transactions or parent-child execution;
- correlate separate logs;
- reconstruct field-level DML assignments;
- group continuation lines into stack traces;
- implement Queueable, Future, or Batch correlation;
- implement `WF_FIELD_UPDATE` support;
- add Salesforce API, persistence, networking, or external AI services.

Query text, identifiers, usernames, and structured messages may contain
sensitive Salesforce information. Reports are not sanitized or anonymized.
