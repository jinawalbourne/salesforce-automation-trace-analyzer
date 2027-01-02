# ADR 0011: Bounded Numeric Parsing in Debug Logs

## Status

Accepted and implemented for Milestone 10.

## Context

Three numeric failures could each stop the analysis of every uploaded file, with
no partial report:

- an inline limit value over 4,300 digits raised `ValueError` during
  interpretation;
- a `used` value far longer than its `limit` raised `OverflowError` in the
  threshold calculation, and slightly smaller ones were reported as `inf%`;
- an elapsed value over 4,300 digits raised `ValueError` during parsing.

## Decision

### One bound, ASCII digits only

Inline limit values and elapsed values are converted to integers only when they
are ASCII digits (`0`-`9`), at most `MAX_NUMERIC_DIGITS = 18` of them. The
constant is defined in `parsing.py`. Digits are counted as written, including
leading zeros, and both checks happen before conversion. The same bound replaces
the one that ADR 0010 set for measurement lines, which were already ASCII-only.
It is this project's choice, not a Salesforce limit.

### Inline limit values

ADR 0012 replaces the digit-run and completeness rules below for inline limit
metric parsing.

This applies to `LIMIT_USAGE_FOR_NS`, `FLOW_ELEMENT_LIMIT_USAGE`,
`FLOW_START_INTERVIEW_LIMIT_USAGE`,
`FLOW_INTERVIEW_FINISHED_LIMIT_USAGE`, and `TESTING_LIMITS`.

- The first digit run after a metric's colon is `used` and the second is
  `limit`. A run is a sequence of Unicode decimal digits, so a non-ASCII digit
  stays part of its run instead of splitting it.
- A run that cannot be read becomes `None` in its own position. The other value
  does not move into it.
- Later runs are never converted.
- A run containing any non-ASCII digit, of any length, raises
  `NON_ASCII_LIMIT_VALUE`. A run of more than 18 ASCII digits raises
  `LIMIT_VALUE_TOO_LARGE`.
- Both are validation issues with severity `WARNING`. A line gets each at most
  once, and can get both. As with any validation issue, the event becomes
  `INCOMPLETE_EVENT`.
- A `LIMIT_USAGE_FOR_NS` header with a valid namespace still opens its
  measurement block.

### Elapsed time

An elapsed value that is over-long or contains a non-ASCII digit becomes
`elapsed_nanoseconds=None` and raises the
parser diagnostic `INVALID_ELAPSED_TIME`, severity `WARNING`. The clock time,
the timestamp's raw text, and the line's classification are kept. A line with an
invalid clock time is still `MALFORMED`, and reports both problems.

### Evidence

The diagnostic and the issues point to the source line and quote none of it. The
parser record keeps the line unchanged, and timestamp raw text is still shown in
reports as before.

### Threshold calculation unchanged

`diagnostics.py` is deliberately unchanged. Every limit value read from a log now
has at most 18 digits, so the ratio stays finite. A `None` value produces no
threshold finding.

## Limitations

- A value of 19 digits or more, or one written with non-ASCII digits, that was
  previously read is now unknown.
- The clock time of a timestamp is not covered and still accepts non-ASCII
  digits.
- `LimitMetric` objects built by hand with huge integers can still overflow the
  threshold calculation. The analyzer does not produce them.
- A metric's `None` value alone does not say whether it was absent or unreadable;
  the validation issues on the same line do.
- Out of scope, and a separate open issue: comma-separated and negative inline
  values are silently misread. `90,000 out of 100,000` is read as 90 of 0, and
  `-90` as 90. Digit-like characters that are not decimal digits, such as
  superscripts, are skipped: `9² out of 100` is read as 9 of 100. ADR 0012
  later fixed these, and also limits which issues affect completeness.
- Database rows, duration, aggregations, source line numbers, and Event
  Monitoring CSV values are not covered.
