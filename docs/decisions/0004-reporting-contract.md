# ADR 0004: Reporting Contract

## Status

Accepted for Milestone 5 implementation. Amended by ADR 0013.

## Context

Milestones 3 and 4 provide deterministic summaries, parser-independent domain
models, and evidence-backed diagnostic findings. The next layer needs to make
those existing results useful for export and presentation without duplicating
analysis or changing the meaning of a finding.

## Decision

Add a frozen, slotted `AnalysisReport` dataclass containing:

- caller-ordered source identities;
- all six Milestone 3 summary results;
- the exact findings tuple returned by `diagnose_traces()`;
- parser diagnostic and domain validation issue counts.

Expose these reporting functions:

```python
build_report(
    traces: Sequence[InterpretedTrace],
    *,
    limit_threshold: float = 0.80,
) -> AnalysisReport
report_to_dict(report: AnalysisReport) -> dict[str, object]
report_to_json(report: AnalysisReport, *, indent: int = 2) -> str
report_to_markdown(report: AnalysisReport) -> str
```

`build_report()` delegates to the existing analysis and diagnostic operations.
It preserves caller source order, keeps timelines separate by source, rejects
duplicate source IDs through the existing validation, and does not reorder,
filter, deduplicate, reinterpret, or regenerate findings.

`report_to_dict()` explicitly converts the supported dataclass graph. Enums use
their values, tuples become arrays, optional values become `null`, and
`datetime.time` values use ISO formatting. `report_to_json()` uses only the
standard-library `json` module with sorted keys and Unicode preserved.
Unsupported values raise `TypeError`; implicit `str()` coercion is not used.
The optional `indent` argument is passed through to `json.dumps()`; supported
standard-library indentation values are preserved and its exceptions propagate
without custom reporting-layer validation.

`report_to_markdown()` renders fixed sections for sources, event counts,
diagnostic coverage, findings, failures, database operations, governor limits,
execution context, and timelines grouped by source. It escapes
source-derived text and omits raw log lines and arbitrary raw payload excerpts
by default.

In the Findings section, `report_to_markdown()` lists findings other than parser
diagnostics first, in report order, and then presents parser diagnostics in
groups (ADR 0013). This order applies to presentation only.
`AnalysisReport.findings`, `report_to_dict()`, and `report_to_json()` keep every
finding as `diagnose_traces()` returned it. No finding is removed, merged,
reinterpreted, or regenerated, and every grouped finding's evidence is listed.

## Consequences

Reporting remains a thin, deterministic composition layer. It introduces no
new diagnostic inference, causal or transaction reconstruction, global
chronology, persistence, external integration, or UI dependency. Reports are
local and in memory. Excluding raw log lines does not anonymize a report:
structured Salesforce fields and diagnostic or exception messages may still be
sensitive, so reports are not sanitized and must be handled accordingly.

JSON and Markdown are the initial output formats. HTML, PDF, CSV, spreadsheet
formats, persistence, and Streamlit presentation are deferred.
