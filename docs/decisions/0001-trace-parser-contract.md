# ADR 0001: Trace Parser Contract

## Status

Accepted for Milestone 2 implementation.

## Context

Salesforce debug logs contain pipe-delimited event lines, timestamps, optional
elapsed-time values, event-specific payloads, headers, and content that may not
match the initial event registry. The parser must preserve evidence while
remaining independent of file I/O, Streamlit, analysis, and causal inference.

## Decision

Implement a stateless `parse_log(log: IngestedLog) -> ParsedTrace` function in a
single `parsing.py` module. The parser will:

- Process the existing `IngestedLog` rather than reading files.
- Create one `TraceRecord` per physical source line.
- Preserve the exact line text, source line number, event identifier, and raw
  payload.
- Classify records as `RECOGNIZED`, `UNKNOWN_EVENT`, `MALFORMED`, or
  `UNSTRUCTURED`.
- Attach non-fatal, line-specific diagnostics to unknown and malformed content.
- Parse local wall-clock time and optional elapsed nanoseconds without inventing
  dates, time zones, or causal relationships.
- Treat unprefixed lines as separate preserved records rather than speculatively
  attaching them to preceding events.
- Keep the initial event registry small and additive.

The parser must satisfy this lossless invariant for every input:

```python
"".join(record.raw_text for record in parsed.records) == log.content
```

Event-specific payload interpretation, execution relationships, transaction
reconstruction, and analysis findings are deferred to later milestones.

## Consequences

The parser is simple, deterministic, and independently testable. Unknown event
types remain available for future registry additions, and malformed or
unstructured content remains recoverable. The initial output does not attempt to
model every Salesforce event or infer relationships that are not explicit in
the source.

Multiline grouping is intentionally deferred until a verified raw-log pattern
and fixture justify a dedicated rule.
