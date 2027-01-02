# ADR 0013: Findings Triage

## Status

Accepted. Implemented for Milestone 12 and awaiting implementation review.

## Context

Parser diagnostics dominate the findings of real debug logs: 965 of 966 in one
profiled log, and 19 of 19, 59 of 60, and 67 of 68 in three others. In a
synthetic log of 1,000 identical unknown-event lines and one exception, the
exception was finding 1,001 of 1,001 and the UI drew 1,006 expanders.

The diagnostics must remain available (ADR 0001, ADR 0003). Only their
presentation is the problem.

## Decision

The UI and the Markdown report show findings other than parser diagnostics
first, then parser diagnostics in groups. `diagnose_traces()`, `AnalysisReport`,
and the JSON output do not change.

### Model

```python
@dataclass(frozen=True, slots=True)
class DiagnosticGroup:
    source_id: str | None
    severity: FindingSeverity
    evidence_status: EvidenceStatus
    message: str
    evidence: tuple[EvidenceRef | None, ...]
```

A group is not a finding. It is not a field of `AnalysisReport` and is never
serialized. `source_id` and an evidence entry are `None` only for a finding
without evidence, which the model allows but the analyzer does not produce.

### Grouping contract

`group_parser_diagnostics(findings)`, in `reporting.py`, returns
`tuple[DiagnosticGroup, ...]`.

- Only `PARSER_DIAGNOSTIC` findings are grouped.
- The key is source ID, severity, evidence status, and message, compared
  exactly. Messages are not parsed or normalized.
- `evidence` holds one entry per finding, in input order. Its length is the
  occurrence count.
- Groups are ordered by first occurrence.
- Sources are never combined.
- The function does not modify its input or create findings.

### Presentation order

This order applies to Markdown and the UI only. The underlying findings keep the
order `diagnose_traces()` returned. Findings other than parser diagnostics keep
their relative order, and parser diagnostic groups follow them.

### Line references

`evidence_line_labels(evidence)`, used by both renderers, returns labels in the
order given, such as `3`, `5-7`, `9`.

- A range joins only single-line references that are adjacent in the given order
  and consecutive.
- A line referenced twice is listed twice.
- A reference spanning several lines is never joined, and is written `span a-b`.
- A missing reference is written `unavailable`.

### UI

- The "Findings" total is unchanged.
- "Diagnostic findings" lists the other findings as before, numbered from 1.
- "Parser diagnostics" follows, with one expander per group, labelled like
  `Group 1: WARNING, 532 occurrences`. Labels contain no source-derived text,
  because Streamlit renders them as Markdown.
- Inside, as plain text: code, source, severity, evidence status, occurrence
  count, message, and line labels, ten to a row.
- With diagnostics but no other findings, the first list reads
  "No findings other than parser diagnostics."

### Markdown

```text
## Findings

- code: ...; severity: ...; evidence_status: ...; source: ...; message: ...

### Parser diagnostics

- occurrences: 532; source: upload-1; severity: WARNING; evidence_status: OBSERVED; message: ...
  - lines: 3, 5-7, 9
```

- Other findings use the existing line format.
- Line labels are written ten to a nested bullet.
- With no findings, the section still reads `- None`.
- With no parser diagnostics, the section is unchanged.
- With diagnostics but no other findings, the first list reads
  `- No findings other than parser diagnostics.`
- All source-derived text is escaped as before.

## Evidence preservation

Every parser diagnostic finding appears in exactly one group, and every line
reference can be recovered in its original order. A count is the number of
diagnostics observed. It adds no finding, status, or severity. Listing every
reference under one message is grouping, not deduplication.

## JSON compatibility

The schema and the serialized bytes are unchanged.

## Exclusions

- Registering more event types.
- Changing findings, diagnostics, severities, or messages.
- Grouping findings other than parser diagnostics.
- Timeline changes, search, or filtering.
- Evidence extraction fixes, automation expectations, Event Monitoring in the
  UI, and any correlation.

## Testing requirements

All log content is synthetic.

- Each key part separates groups: source, severity, status, and message.
- Groups partition the parser diagnostics, and counts sum to their number.
- Findings are equal before and after grouping and rendering.
- Line labels: one line, long runs, broken runs, repeated lines, multi-line
  spans, and missing evidence. Expanding them restores the references.
- Other findings keep their content and order.
- JSON for each existing log fixture matches a digest recorded before the
  implementation.
- Markdown: no findings, no diagnostics, only diagnostics, both, and escaping.
- UI: the expander count equals the other findings plus the groups plus the
  summary expanders. Labels contain no message text.
- Existing tests pass unchanged.

## Consequences

Repeated diagnostics no longer push other findings out of view.

Trade-offs and limitations:

- UI and Markdown order differs from JSON, and a finding's UI number is not its
  position in JSON.
- Findings other than parser diagnostics are still listed one by one. Each
  malformed line also produces a domain validation finding, so 1,000 malformed
  lines still give 1,000 findings in the first list.
- Messages that quote source text, such as an unparsable timestamp, form a
  group for each distinct value.
- The timeline still lists every line.
