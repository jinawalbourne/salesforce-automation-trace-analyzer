from datetime import time

from salesforce_automation_trace_analyzer.models import (
    AnalysisFinding,
    DomainTimestamp,
    EvidenceRef,
    EvidenceStatus,
    FindingCode,
    FindingSeverity,
    SourceIdentity,
)


def test_evidence_status_separates_epistemic_state_from_execution_outcome() -> None:
    assert EvidenceStatus.OBSERVED.value == "OBSERVED"
    assert EvidenceStatus.INFERRED.value == "INFERRED"
    assert EvidenceStatus.NOT_OBSERVED.value == "NOT_OBSERVED"
    assert EvidenceStatus.UNKNOWN.value == "UNKNOWN"


def test_evidence_reference_can_distinguish_overlapping_line_numbers() -> None:
    first = EvidenceRef("transaction-a", 1, 1)
    second = EvidenceRef("transaction-b", 1, 1)

    assert first != second


def test_domain_timestamp_preserves_parser_values_without_timezone_invention() -> None:
    timestamp = DomainTimestamp("17:38:31.0 (1017687)", time(17, 38, 31), 1_017_687)

    assert timestamp.raw_text == "17:38:31.0 (1017687)"
    assert timestamp.local_time == time(17, 38, 31)
    assert timestamp.elapsed_nanoseconds == 1_017_687


def test_analysis_finding_requires_machine_readable_code() -> None:
    finding = AnalysisFinding(
        code=FindingCode.PARSER_DIAGNOSTIC,
        evidence=EvidenceRef("source", 1, 1),
        message="diagnostic",
        severity=FindingSeverity.WARNING,
    )

    assert finding.code is FindingCode.PARSER_DIAGNOSTIC
