# ADR 0010: Debug-Log Governor-Limit Blocks

## Status

Accepted and implemented for Milestone 9. Real debug logs were profiled first
(see below).

## Context

Debug logs can print limit usage as a `LIMIT_USAGE_FOR_NS` line followed by
indented measurement lines. The interpreter reads only metrics on the event
line itself, so high usage in such a block produces no finding.

## Real-log profiling

Two real debug logs from a Salesforce Developer Edition org were inspected.
Both were generated through Execute Anonymous, at API version 68.0, with Apex
Profiling at `INFO`, not `FINEST`. They were read without modification and
remain outside the repository.

### Confirmed by both logs

- One `CUMULATIVE_LIMIT_USAGE` block, closed by `CUMULATIVE_LIMIT_USAGE_END`.
  Neither marker has a payload.
- One `LIMIT_USAGE_FOR_NS` header in the block, for the default namespace, with
  a trailing `|`.
- 13 consecutive measurement lines, each indented by two spaces and written as
  `label: used out of limit`. The longest numbers were 2 digits (`used`) and
  8 digits (`limit`).
- No blank or other line between the header and the measurements.
- An empty line after the final measurement and before
  `CUMULATIVE_LIMIT_USAGE_END`. This is consistent with the rule that a blank
  line closes an active block.

The larger log reported 95 of 100 SOQL queries, and that line carried the
`******* CLOSE TO LIMIT` annotation after one space.

### Not verified by these logs

- custom, missing or invalid namespaces;
- a header outside a cumulative section;
- multiple blocks, including repeated namespaces;
- truncated logs or blocks;
- nonmatching or malformed lines, and measurement-like lines outside a block;
- an event line, rather than a blank line, closing an active block;
- tab indentation, empty labels and over-long numbers;
- other suffixes and number formats;
- inline metrics and zero limits;
- other log sources, profiling levels and API versions.

The rules for these cases are design decisions, not observed behaviour.
Fixtures are synthetic, with invented namespaces and values. If a later log
shows a different layout, revise this ADR.

## Decision

### Parser

Register `CUMULATIVE_LIMIT_USAGE` and `CUMULATIVE_LIMIT_USAGE_END` as
governor-limit events. Parsing stays one record per physical line, and
indented lines stay `UNSTRUCTURED` parser records.

### Measurement lines

Inside an active block, a measurement line is an `UNSTRUCTURED` record of the
form

```text
indent label ":" [space] used " out of " limit [suffix]
```

- `indent` is all the leading spaces and tabs, at least one.
- `label` is required. It starts at the first character after the indent, must
  not be empty, and is kept exactly as written. It is the metric's identity. A
  line such as `  : 99 out of 100` is not a measurement.
- `label` ends at the first `:` that is followed by `[space]`, one or more
  ASCII digits, `" out of "` and one or more ASCII digits. The rest of the
  grammar is then checked from that `:`. If it fails, the line is not a
  measurement; no later `:` is tried.
- `[space]` is at most one ASCII space.
- `used` and `limit` are each 1 to 18 ASCII digits.
- `suffix` begins at the first non-digit character after `limit`. Whitespace
  between `limit` and any other text is required, not optional: that first
  non-digit character must be a space or tab, and the first character after
  the whitespace must not be a digit. So `100,000`, `100abc` and `1 000` are
  not measurements. Whitespace alone at the end of the line is not a suffix.
  The line ending is not part of the suffix.

The evidence for a measurement is the complete original source line, including
any suffix.

### Bounded numeric parsing

The length of each number is checked before conversion, so no unbounded
integer conversion occurs and an over-long value cannot raise an exception.
The 18-digit bound is this project's choice, not a Salesforce limit; every
such value fits a signed 64-bit integer. A line that looks like a measurement
but has a longer number is nonmatching:

- inside an active block, it closes the block and gets
  `UNRECOGNIZED_LIMIT_LINE`;
- outside an active block, it stays `UNSTRUCTURED` with no new issue.

Its source text is preserved unchanged.

### Association

- A `LIMIT_USAGE_FOR_NS` event with a valid namespace opens a block.
- Only immediately consecutive measurement lines belong to it.
- Any other record closes it: a blank or whitespace-only line, a non-indented
  line, a nonmatching indented line, or any event line, including
  `CUMULATIVE_LIMIT_USAGE_END`.
- A new header with a valid namespace opens a new block, even if the namespace
  repeats.
- A nonmatching, non-blank indented `UNSTRUCTURED` line that closes a block
  stays `UNSTRUCTURED` and gets the issue `UNRECOGNIZED_LIMIT_LINE`, with
  severity `WARNING`.
- Outside an active block, nothing is read as a measurement. A line that
  resembles one stays `UNSTRUCTURED` with no new issue.

The cumulative markers do not control association. A `LIMIT_USAGE_FOR_NS`
event with a valid namespace opens a block whether or not
`CUMULATIVE_LIMIT_USAGE` precedes it, and no cumulative-section state is kept.
Either cumulative marker closes an active block, as any event line does, with
no issue and whether or not it has a matching partner. Observations are not
labelled as cumulative or otherwise.

`AGENTS.md` says: "Do not infer field updates, call hierarchy, Flow paths,
transactions, or relationships from timestamps or proximity." This association
is the only exception to that rule. It represents documented Salesforce log
layout. `AGENTS.md` records the exception.

ADR 0001 keeps unprefixed lines as separate records and defers multiline
grouping "until a verified raw-log pattern and fixture justify a dedicated
rule". This ADR defines that rule for governor-limit blocks only, based on the
profiled pattern above; the synthetic fixture is part of implementation. The
parser still keeps one record per line, and association happens in
interpretation.

### Namespaces

A namespace is valid when the first payload part is non-blank and contains no
`:` (which would make it an inline metric). It is kept verbatim. A header with
a missing or invalid namespace is preserved with a diagnostic
(`INVALID_LIMIT_NAMESPACE`, or the existing `MISSING_PAYLOAD`) and opens no
block. Its inline metrics are kept, without a namespace.
`INVALID_LIMIT_NAMESPACE` has severity `WARNING`, the default for validation
issues.

### Evidence status

Measurements are `OBSERVED`:

- the numbers are directly present on the measurement's own source line;
- the namespace comes from the preceding `LIMIT_USAGE_FOR_NS` header through
  the documented structural relationship, and `header_evidence` points to it.

`OBSERVED` does not mean the namespace text appears on the measurement line. It
implies no causality, execution order or transaction relationship. No new
status value or field is added. Threshold findings remain `INFERRED`
(ADR 0003).

### Suffixes

A suffix does not invalidate a measurement. The raw line remains the evidence;
domain models do not copy it. The recognized annotation is
`******* CLOSE TO LIMIT`, observed in a real log. A suffix is recognized only
if, with surrounding spaces and tabs removed, its complete content is exactly
that text; it then raises no issue. Any other suffix raises the issue
`UNRECOGNIZED_LIMIT_SUFFIX`, with severity `INFO`.

### Markers

Both cumulative events are recognized markers with no details and no
missing-payload issue. They are never paired.

### Models

- `LimitMetric`: unchanged.
- `LimitMeasurement` (new): `evidence` (its own line), `metric`, `namespace`,
  `header_evidence`.
- `RecordInterpretation`: optional `measurement`. A measurement line has
  disposition `LIMIT_MEASUREMENT` and no `DomainEvent`; the disposition and the
  measurement are required together.
- `LimitUsageDetails`: keeps its role for inline metrics and gains an optional
  `namespace`.
- `LimitUsageObservation`: gains optional `namespace` and `header_evidence`.
  For a measurement, `evidence` is the metric line and `event_type` is
  `LIMIT_USAGE_FOR_NS`. For an inline observation, `header_evidence` is
  `None`.
- `TimelineEntry`: unchanged.
- No block model.

Every physical line keeps exactly one interpretation entry and its own
evidence.

### Analysis and presentation

- `summarize_limit_usage()` reports inline metrics and measurements. A header
  may contribute both; neither replaces the other.
- An event with no metrics creates no observation. This includes the
  cumulative markers, and any Flow limit or testing-limit event from which no
  metric is read. Their records, timeline entries and event counts are kept,
  and events that yield metrics are reported as before.
- Existing threshold rules apply to every metric with valid numbers, whatever
  its label.
- Truncated blocks keep what was seen. Completeness is never claimed.
- Repeated observations are never summed, merged or deduplicated.
- A zero limit is preserved; no ratio is calculated for it.
- The Markdown summary and the UI panel show the namespace when present.
- When there are no observations, both read
  "No governor-limit observations found."
- Timeline entries for measurement lines show disposition and source lines.

## Consequences

High usage in blocks becomes visible. JSON gains fields, disposition counts
gain `LIMIT_MEASUREMENT`, and marker lines no longer raise unknown-event
diagnostics. A header without a valid namespace becomes `INCOMPLETE_EVENT`.
Finding messages are unchanged and do not name the namespace; their evidence
line identifies the observation. Issue messages never quote source lines.

## Limitations

- One unrecognized or blank line ends a block. Later measurement lines are not
  read, and only an unrecognized indented line that closes the block is
  diagnosed. A blank line gives no warning.
- A truncated block cannot be reliably detected.
- Unindented and other limit layouts are not read.
- Filtered views of the source are outside this contract.
- Other unregistered events can still produce unknown-event diagnostics,
  potentially outnumbering governor-limit findings. Reducing general
  unknown-event diagnostics is outside M9.

## Testing requirements

All fixtures are synthetic. Actual Salesforce log content is never copied into
the repository.

Measurement grammar:

- valid lines, and each invalid form, including `100,000`, `100abc`, `1 000`
  and two spaces after the colon;
- space and tab indentation;
- empty labels, labels containing `:`, and a line whose first candidate fails
  but has a later valid-looking one, which is rejected;
- 18-digit acceptance and 19-digit rejection, for `used` and `limit`, inside
  and outside a block, without interpretation aborting;
- the recognized annotation with no issue, and other suffixes with
  `UNRECOGNIZED_LIMIT_SUFFIX`.

Association and namespaces:

- every closing condition: blank line, whitespace-only line, non-indented line,
  nonmatching indented line, event line including the end marker, new header
  and end of file;
- measurement-like lines outside an active block;
- valid, custom, invalid and missing namespaces;
- multiple blocks, including repeated namespaces;
- inline and multiline metrics on the same header;
- the cumulative markers: no details and no missing-payload issue;
- a header with no preceding start marker;
- a second start marker, and an end marker, during an active measurement block;
- an end marker with no preceding start marker;
- in these marker cases, that markers close active blocks, raise no pairing
  diagnostic and do not stop a later valid header from opening a block.

Models, analysis and presentation:

- one interpretation entry per physical line, with its evidence and source
  line, including malformed, unknown and unstructured records;
- `header_evidence` set for measurements and `None` for inline observations;
- issue codes, severities, and messages that quote no source line;
- events without metrics producing no observation;
- zero limits;
- existing threshold behaviour and unchanged finding messages;
- JSON disposition counts;
- the namespace in the Markdown summary and UI panel;
- the empty-state wording in Markdown and the UI;
- timeline entries for measurement lines.

## Related issue, not addressed here

Inline limit metrics were previously converted without a bound. A number over
4,300 digits raised `ValueError`, and a far smaller one could raise
`OverflowError` in the threshold calculation; either aborted the analysis. This
predated Milestone 9. Milestone 10 (ADR 0011) fixed it.
