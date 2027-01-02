"""Findings triage: grouped parser diagnostics for display (ADR 0013).

All log content here is invented.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import replace
from pathlib import Path

import pytest

from salesforce_automation_trace_analyzer.application import analyze_sources
from salesforce_automation_trace_analyzer.models import (
    AnalysisFinding,
    AnalysisReport,
    DiagnosticGroup,
    EvidenceRef,
    EvidenceStatus,
    FindingCode,
    FindingSeverity,
)
from salesforce_automation_trace_analyzer.reporting import (
    evidence_line_labels,
    group_parser_diagnostics,
    report_to_json,
    report_to_markdown,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "salesforce"

# SHA-256 of report_to_json(), recorded before Milestone 12 was implemented.
JSON_DIGESTS = {
    "basic_events.log": (
        "a2700854b59c0c089cabd2249835f8ed06973f70990353125ab9ec952c32cae5"
    ),
    "exceptions_and_context.log": (
        "f8a6453d8eea26eebd276516321b20d5c58dab0671b02639878f651704f28a55"
    ),
    "flow_database_and_limits.log": (
        "6816a140998a9cd1e1611df89946557217f3e993a4427b07a62fadd46ac0923c"
    ),
    "governor_limit_blocks.log": (
        "7a14d13dae617b9defc05908c59683020a4812008e6be93e220ee4cf65a9f80c"
    ),
    "multiline_content.log": (
        "b821aeaef1d150b12ddb0e20ebee398d0cdab2855665ea40b0957a18f841323e"
    ),
    "synchronous_automation_details.log": (
        "5d16c1fa3fba93680bdc066c8d6e766a4a782c158fa3123066080916f7edea53"
    ),
    "unknown_malformed_and_unstructured.log": (
        "209ed61b7073cc11c340343b367abad74f11c204f6df42d63b8f68b27a57d046"
    ),
}
# The same for report_to_markdown(), for fixtures without parser diagnostics.
MARKDOWN_DIGESTS = {
    "basic_events.log": (
        "d25b265d80f5acb24331dd64c280f7b58ff06c4c22e283d32d4cbeeffffd3de8"
    ),
    "exceptions_and_context.log": (
        "7a7f84d9503cb8da21592f5b47b0056b8677bef4d918259ed9a075415eff9329"
    ),
    "flow_database_and_limits.log": (
        "41324651c70f66bf3dc778b2bfd216bf544ea150a215741b782b28fd30fe0e17"
    ),
    "governor_limit_blocks.log": (
        "071e6e3a43fb527b9819ab0421ac8c75408aeed5e3634af6863e7d6fa8db30e2"
    ),
    "multiline_content.log": (
        "89c57ff0a7c19e4add5d7c0c2c4e9d9ee83cd9173c540e5a85bc2fcdc7246901"
    ),
    "synchronous_automation_details.log": (
        "c313d2c946f43b22eed7a89c933a896141184464fc403fb8e0e517ad12c9ec16"
    ),
}


def _upload(content: bytes, name: str = "triage.log") -> io.BytesIO:
    stream = io.BytesIO(content)
    stream.name = name
    return stream


def _report(*sources: tuple[str, str]) -> AnalysisReport:
    return analyze_sources(
        [(source_id, _upload(text.encode())) for source_id, text in sources]
    )


def _finding(
    line: int | None = 1,
    *,
    end: int | None = None,
    source: str = "a",
    message: str = "CODE: message",
    severity: FindingSeverity = FindingSeverity.WARNING,
    status: EvidenceStatus = EvidenceStatus.OBSERVED,
    code: FindingCode = FindingCode.PARSER_DIAGNOSTIC,
) -> AnalysisFinding:
    evidence = None if line is None else EvidenceRef(source, line, end or line)
    return AnalysisFinding(code, evidence, message, severity, status)


def _findings_section(markdown: str) -> str:
    return markdown.split("## Findings\n", 1)[1].split("\n## ", 1)[0].strip("\n")


@pytest.mark.parametrize("name", sorted(JSON_DIGESTS))
def test_json_is_byte_identical_to_the_recorded_baseline(name: str) -> None:
    report = analyze_sources(
        [("fixture", _upload((FIXTURES / name).read_bytes(), name))]
    )

    digest = hashlib.sha256(report_to_json(report).encode()).hexdigest()

    assert digest == JSON_DIGESTS[name]
    if name in MARKDOWN_DIGESTS:
        markdown = report_to_markdown(report).encode()
        assert hashlib.sha256(markdown).hexdigest() == MARKDOWN_DIGESTS[name]


def test_every_log_fixture_has_a_recorded_digest() -> None:
    assert {path.name for path in FIXTURES.glob("*.log")} == set(JSON_DIGESTS)


@pytest.mark.parametrize(
    "difference",
    [
        {"source": "b"},
        {"severity": FindingSeverity.INFO},
        {"status": EvidenceStatus.UNKNOWN},
        {"message": "CODE: message "},
    ],
    ids=["source", "severity", "status", "message"],
)
def test_each_key_part_separates_groups(difference: dict) -> None:
    groups = group_parser_diagnostics([_finding(1), _finding(2, **difference)])

    assert [len(group.evidence) for group in groups] == [1, 1]


def test_groups_follow_first_occurrence_and_keep_input_order() -> None:
    findings = [
        _finding(9, message="B"),
        _finding(1, message="A"),
        _finding(3, message="B"),
        _finding(2, message="A"),
    ]

    groups = group_parser_diagnostics(findings)

    assert groups == (
        DiagnosticGroup(
            "a",
            FindingSeverity.WARNING,
            EvidenceStatus.OBSERVED,
            "B",
            (findings[0].evidence, findings[2].evidence),
        ),
        DiagnosticGroup(
            "a",
            FindingSeverity.WARNING,
            EvidenceStatus.OBSERVED,
            "A",
            (findings[1].evidence, findings[3].evidence),
        ),
    )


@pytest.mark.parametrize(
    "code",
    [code for code in FindingCode if code is not FindingCode.PARSER_DIAGNOSTIC],
)
def test_only_parser_diagnostics_are_grouped(code: FindingCode) -> None:
    assert group_parser_diagnostics([_finding(code=code)]) == ()


def test_grouping_does_not_change_its_input() -> None:
    findings = [_finding(2), _finding(1), _finding(2)]
    before = [replace(finding) for finding in findings]
    identities = [id(finding) for finding in findings]

    (group,) = group_parser_diagnostics(findings)

    assert findings == before
    assert [id(finding) for finding in findings] == identities
    assert all(
        entry is finding.evidence
        for entry, finding in zip(group.evidence, findings)
    )


def test_findings_without_evidence_are_kept() -> None:
    (group,) = group_parser_diagnostics([_finding(None), _finding(None)])

    assert group.source_id is None
    assert group.evidence == (None, None)
    assert evidence_line_labels(group.evidence) == ("unavailable", "unavailable")


def test_empty_input() -> None:
    assert group_parser_diagnostics([]) == ()
    assert evidence_line_labels([]) == ()


def _expand(labels: tuple[str, ...]) -> list[tuple[int, int] | None]:
    spans: list[tuple[int, int] | None] = []
    for label in labels:
        if label == "unavailable":
            spans.append(None)
        elif label.startswith("span "):
            start, end = label[5:].split("-")
            spans.append((int(start), int(end)))
        else:
            start, _, end = label.partition("-")
            spans.extend((n, n) for n in range(int(start), int(end or start) + 1))
    return spans


@pytest.mark.parametrize(
    ("spans", "labels"),
    [
        ([(3, 3)], ("3",)),
        ([(1, 1), (2, 2), (3, 3)], ("1-3",)),
        ([(n, n) for n in range(10, 5011)], ("10-5010",)),
        ([(3, 3), (5, 5), (6, 6), (7, 7), (9, 9)], ("3", "5-7", "9")),
        ([(3, 3), (3, 3), (4, 4)], ("3", "3-4")),
        ([(3, 3), (4, 4), (4, 4)], ("3-4", "4")),
        ([(5, 5), (4, 4)], ("5", "4")),
        ([(1, 1), (5, 5), (2, 2)], ("1", "5", "2")),
        ([(1, 1), (2, 3), (4, 4)], ("1", "span 2-3", "4")),
        ([(2, 3), (4, 5)], ("span 2-3", "span 4-5")),
        ([(1, 1), None, (2, 2)], ("1", "unavailable", "2")),
    ],
)
def test_line_labels_can_be_expanded_back(
    spans: list[tuple[int, int] | None], labels: tuple[str, ...]
) -> None:
    evidence = [None if span is None else EvidenceRef("a", *span) for span in spans]

    assert evidence_line_labels(evidence) == labels
    assert _expand(labels) == spans


def test_groups_partition_the_parser_diagnostics_of_a_report() -> None:
    text = (
        "10:00:00.1|NEW_ONE|a\n10:00:00.1|NEW_TWO|b\n10:00:00.1|NEW_ONE|c\n"
        "10:00:00.1|\n99:00:00.1|USER_DEBUG|x\n"
    )
    report = _report(("first", text), ("second", text))
    before = report.findings
    diagnostics = [
        finding
        for finding in report.findings
        if finding.code is FindingCode.PARSER_DIAGNOSTIC
    ]

    groups = group_parser_diagnostics(report.findings)
    report_to_markdown(report)

    assert report.findings is before
    assert sorted(
        (entry.source_id, entry.source_line_start)
        for group in groups
        for entry in group.evidence
    ) == sorted(
        (finding.evidence.source_id, finding.evidence.source_line_start)
        for finding in diagnostics
    )
    assert all(
        {entry.source_id for entry in group.evidence} == {group.source_id}
        for group in groups
    )
    assert [group.source_id for group in groups] == ["first"] * 4 + ["second"] * 4


def test_markdown_without_findings_or_without_diagnostics() -> None:
    assert _findings_section(report_to_markdown(_report())) == "- None"

    section = _findings_section(
        report_to_markdown(_report(("a", "10:00:00.1|FATAL_ERROR|System.X: y\n")))
    )

    assert section.startswith("- code: EXPLICIT\\_FATAL\\_ERROR;")
    assert "Parser diagnostics" not in section


def test_markdown_with_only_diagnostics() -> None:
    text = "10:00:00.1|NEW_ONE|a\n10:00:00.1|NEW_ONE|b\nplain\n10:00:00.1|NEW_ONE|c\n"

    section = _findings_section(report_to_markdown(_report(("a", text))))

    assert section.split("\n") == [
        "- No findings other than parser diagnostics.",
        "",
        "### Parser diagnostics",
        "",
        "- occurrences: 3; source: a; severity: WARNING; evidence_status: OBSERVED; "
        "message: UNKNOWN\\_EVENT\\_TYPE: Event type 'NEW\\_ONE' is not in the initial "
        "event registry\\.",
        "  - lines: 1-2, 4",
    ]


def test_markdown_lists_other_findings_first_and_in_order() -> None:
    report = _report(
        (
            "a",
            "10:00:00.1|NEW_ONE|a\n10:00:00.1|FATAL_ERROR|System.X: first\n"
            "10:00:00.1|NEW_ONE|b\n10:00:00.1|FATAL_ERROR|System.X: second\n",
        )
    )

    section = _findings_section(report_to_markdown(report))

    assert section.index("first") < section.index("second")
    assert section.index("second") < section.index("### Parser diagnostics")
    assert "  - lines: 1, 3" in section
    assert [finding.code.value for finding in report.findings] == [
        "PARSER_DIAGNOSTIC",
        "EXPLICIT_FATAL_ERROR",
        "PARSER_DIAGNOSTIC",
        "EXPLICIT_FATAL_ERROR",
    ]


def test_markdown_writes_ten_labels_to_a_bullet() -> None:
    text = "10:00:00.1|NEW_ONE|a\nplain\n" * 25

    section = _findings_section(report_to_markdown(_report(("a", text))))

    rows = [line for line in section.split("\n") if line.startswith("  - lines: ")]
    assert [len(row[len("  - lines: "):].split(", ")) for row in rows] == [10, 10, 5]


def test_markdown_escapes_group_text() -> None:
    report = replace(
        _report(),
        findings=(_finding(source="x|*y*", message="[link] `tick`\nnext"),),
    )

    section = _findings_section(report_to_markdown(report))

    assert "source: x\\|\\*y\\*;" in section
    assert "message: \\[link\\] \\`tick\\`<br>next" in section
