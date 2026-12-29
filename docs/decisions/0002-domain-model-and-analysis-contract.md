# ADR 0002: Domain Model and Analysis Contract

## Status

Accepted and implemented for Milestone 3.

## Context

Milestone 2 deliberately produced parser-specific, lossless records. Later
features need stable domain objects and useful deterministic summaries without
duplicating raw evidence or making unsupported claims about Salesforce
execution relationships.

## Decision

Introduce a domain model layer under `models/` and an `interpretation.py`
adapter. The dependency direction is:

```text
parsing -> interpretation -> domain models -> analysis
```

The adapter exposes:

```python
interpret_trace(parsed, *, source) -> InterpretedTrace
```

`SourceIdentity.source_id` is caller-supplied and must be unique for a set of
analysis inputs. Each parser record creates exactly one `RecordInterpretation`
in source order. Unknown, malformed, unstructured, and incomplete records are
retained through an `EvidenceRef` and optional validation issues. Domain models
contain no raw source text; callers retain the parsed sources or an equivalent
registry for evidence resolution.

`InterpretedTrace.diagnostics` retains every parser diagnostic as a
parser-independent `DomainDiagnostic`, preserving its original code, message,
severity, source identity, source span, and ordering. These parser diagnostics
remain separate from `DomainValidationIssue` values attached to records for
interpretation-level issues such as incomplete payloads.

`EvidenceStatus` describes the epistemic state of evidence and is separate from
`ExecutionOutcome`. Initial analysis does not use `INFERRED`. An
`EXCEPTION_THROWN` observation has unknown execution outcome. `FATAL_ERROR`,
`FLOW_ELEMENT_ERROR`, and `FLOW_ELEMENT_FAULT` are explicit failed observations
of the represented event or Flow element, not proof that an entire transaction
failed.

The initial analysis API contains six independent operations:

- `count_events`
- `summarize_timeline`
- `summarize_failures`
- `summarize_database_operations`
- `summarize_limit_usage`
- `summarize_execution_context`

They accept an ordered sequence of `InterpretedTrace` objects, reject duplicate
source IDs, and return immutable dataclass results. Results preserve source
input order and physical record order. They do not pair begin/end events,
calculate durations, merge logs into global chronology, or infer causal,
transaction, parent-child, or cross-log relationships.

`count_events.interpreted_events` counts all represented `DomainEvent` objects,
including incomplete events. `complete_events` and `incomplete_events` provide
the explicit breakdown.

## Consequences

The parser remains reusable and lossless while analysis receives a stable,
parser-independent vocabulary. Evidence can be resolved without copying raw
text into every domain object. Payload interpretation is intentionally bounded
to typed details for Apex, Flow, database, exception, limit, context, and
platform-event observations. Missing or malformed fields remain optional and
produce validation issues rather than aborting the complete interpretation.

The model is not yet a reporting framework, transaction graph, or causal
diagnostic engine. Those capabilities require separate approved designs.
