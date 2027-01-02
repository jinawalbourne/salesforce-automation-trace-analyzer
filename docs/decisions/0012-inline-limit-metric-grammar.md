# ADR 0012: Inline Limit Metric Grammar

## Status

Accepted. Implemented for Milestone 11; implementation reviewed and approved.

## Context

Inline limit metrics were read by taking the first two digit runs after a colon
and ignoring everything else. `900 out of 1,000` was read as 900 of 1, which
reported high usage that did not exist, and `95,000 out of 100,000` was read as
95 of 0, which hid real high usage.

### Evidence

Two debug logs from a Developer Edition org, at API version 68.0 with Workflow
at `FINER`, were profiled and remain outside the repository.

- `FLOW_START_INTERVIEW_LIMIT_USAGE` and
  `FLOW_INTERVIEW_FINISHED_LIMIT_USAGE` carry one `name: used out of limit`
  part and no interview ID.
- `FLOW_ELEMENT_LIMIT_USAGE` carries a sentence such as
  `3 ms CPU time, total 24 out of 15000`, with no colon.
- `TESTING_LIMITS` has no payload and is followed by a `LIMIT_USAGE_FOR_NS`
  block.

A lone value, an inline suffix, and inline metrics on `LIMIT_USAGE_FOR_NS` or
`TESTING_LIMITS` were not observed. Those rules are design decisions. Fixtures
are synthetic.

## Decision

### Grammar

Each `|` part of a registered limit event that contains `:` is one metric:

```text
name ":" [ws] used [ ws "out of" ws limit [ ws suffix ] ] [ws]
```

- `ws` is one or more spaces or tabs.
- `"out of"` is lowercase, with exactly one ordinary space inside it. `/` and
  `of` are not separators.
- `name` is the text before the first `:`, trimmed, and must not be empty.
- `used` and `limit` are 1 to 18 ASCII digits (ADR 0011). Signs, thousands
  separators, decimal points, and other characters are not removed.
- A value without `out of` must be the whole text after the colon.
- `suffix` must not begin with any Unicode digit; if it does, the whole text
  after `out of` is a malformed limit.

An unreadable value is `None` in its own position, and the other value is kept
when `out of` separates them. A part with no name produces no metric.

### Issues

Each code is reported at most once per line, with the line as evidence. Messages
quote no log text.

| Code | Severity | Reported for |
|---|---|---|
| `LIMIT_VALUE_TOO_LARGE` | `WARNING` | More than 18 ASCII digits |
| `NON_ASCII_LIMIT_VALUE` | `WARNING` | A value with a non-ASCII decimal digit |
| `MALFORMED_LIMIT_VALUE` | `WARNING` | Any other unreadable or missing value, or a missing name |
| `UNRECOGNIZED_LIMIT_SUFFIX` | `INFO` | Text after the limit other than `******* CLOSE TO LIMIT`; values are read |
| `UNREAD_LIMIT_TEXT` | `INFO` | A part with no `:` containing `digits out of digits` |

An event is `INCOMPLETE_EVENT` only if it has an issue more severe than `INFO`.

### The namespace slot

A valid first part of a `LIMIT_USAGE_FOR_NS` payload is a namespace and is not
checked. An invalid one is reported as `INVALID_LIMIT_NAMESPACE`, and is still
read as a metric when it has a colon and a name (ADR 0010). It gets no
`MALFORMED_LIMIT_VALUE`, `UNRECOGNIZED_LIMIT_SUFFIX`, or `UNREAD_LIMIT_TEXT`,
but keeps the ADR 0011 issues `LIMIT_VALUE_TOO_LARGE` and
`NON_ASCII_LIMIT_VALUE`. Later parts are checked as usual.

### `TESTING_LIMITS`

The marker needs no payload. A `LIMIT_USAGE_FOR_NS` block after it is read as
any other block (ADR 0010). It is not associated with the marker or labelled as
test usage.

### Unchanged

Measurement lines keep the ADR 0010 grammar, and `diagnostics.py` is unchanged.

## Limitations

- `FLOW_ELEMENT_LIMIT_USAGE` sentences are noticed but not read.
- `FLOW_BULK_ELEMENT_LIMIT_USAGE` and `LIMIT_USAGE` are not registered events.
- In an invalid namespace slot, a malformed value can be unknown with only the
  namespace issue to explain it.
- Blocks before and after `TESTING_LIMITS` differ only by their line numbers.
- A layout not yet observed may be rejected with a warning.
