# ADR 0003: Diagnostic Analysis Contract

## Status

Accepted for Milestone 4 implementation.

## Context

Milestone 3 provides parser-independent domain events, preserved parser
diagnostics, domain validation issues, and deterministic summaries. The next
layer must turn that evidence into useful findings without duplicating parser
logic or making unsupported causal claims.

## Decision

Implement `diagnose_traces()` in `diagnostics.py`:

```python
diagnose_traces(
    traces: Sequence[InterpretedTrace],
    *,
    limit_threshold: float = 0.80,
) -> tuple[AnalysisFinding, ...]
```

`AnalysisFinding` receives a required machine-readable `FindingCode`. The
initial codes are:

- `PARSER_DIAGNOSTIC`
- `DOMAIN_VALIDATION_ISSUE`
- `INCOMPLETE_EVENT`
- `EXPLICIT_EXCEPTION`
- `EXPLICIT_FATAL_ERROR`
- `FLOW_ELEMENT_FAILURE`
- `HIGH_LIMIT_USAGE`

Every parser diagnostic and every domain validation issue generates exactly one
finding through a single-pass generation path. Distinct source observations are
never collapsed by content-based deduplication.

Findings are ordered by caller source order, physical source-line order, and
same-line priority: parser diagnostics, domain validation issues, explicit
event findings, then governor-limit findings. Original order is preserved
within each priority group.

Parser `INFO` severity maps to finding `INFO`; parser `WARNING` maps to finding
`WARNING`. Unsupported severities raise a clear error rather than being
silently downgraded.

Governor-limit findings are emitted only for an evidence-backed integer `used`
value that is non-negative, an integer positive `limit`, and a present evidence
reference. The inclusive threshold range is 0.0 through 1.0, with a default of
0.80. A qualifying finding is `INFERRED` and states only that observed usage
meets or exceeds the configured threshold. It does not predict exhaustion,
failure, rejection, causality, or cross-log aggregation.

Platform-event-specific findings are deferred. The operation does not perform
transaction reconstruction, causal inference, parent-child inference, global
chronology, event pairing, duration calculation, or Queueable identification.

## Consequences

Diagnostic analysis remains a small standard-library module over existing
domain models and analysis summaries. It produces structured findings suitable
for a future reporting layer while leaving presentation concerns deferred.
Evidence status remains explicit: directly logged observations are `OBSERVED`,
while the configured governor-limit threshold classification is `INFERRED`.
