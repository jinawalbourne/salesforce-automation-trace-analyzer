from __future__ import annotations

import io

import pytest

from salesforce_automation_trace_analyzer.application import analyze_sources
from salesforce_automation_trace_analyzer.ingestion import (
    InvalidLogInputError,
    LogEncodingError,
    UnreadableLogError,
    UnsupportedLogTypeError,
)
from salesforce_automation_trace_analyzer.models import (
    EvidenceRef,
    FindingCode,
    RecordDisposition,
)
from salesforce_automation_trace_analyzer.reporting import report_to_markdown


def _upload(content: bytes, filename: str = "trace.log") -> io.BytesIO:
    source = io.BytesIO(content)
    source.name = filename  # type: ignore[attr-defined]
    return source


def test_analyze_sources_runs_the_pipeline_and_preserves_source_order() -> None:
    report = analyze_sources(
        (
            ("first", _upload(b"17:38:31.0|EXECUTION_STARTED\n", "first.log")),
            ("second", _upload(b"17:38:30.0|EXECUTION_FINISHED\n", "second.log")),
        )
    )

    assert [source.source_id for source in report.sources] == ["first", "second"]
    assert [source.filename for source in report.sources] == [
        "first.log",
        "second.log",
    ]
    assert [timeline.source.source_id for timeline in report.timeline.sources] == [
        "first",
        "second",
    ]


def test_duplicate_filenames_keep_distinct_caller_source_ids() -> None:
    report = analyze_sources(
        (
            ("upload-1", _upload(b"first\n", "duplicate.log")),
            ("upload-2", _upload(b"second\n", "duplicate.log")),
        )
    )

    assert [source.source_id for source in report.sources] == [
        "upload-1",
        "upload-2",
    ]
    assert [source.filename for source in report.sources] == [
        "duplicate.log",
        "duplicate.log",
    ]


def test_duplicate_explicit_source_ids_are_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate source ID"):
        analyze_sources(
            (
                ("same", _upload(b"first\n")),
                ("same", _upload(b"second\n")),
            )
        )


def test_threshold_is_passed_to_diagnostic_analysis() -> None:
    report = analyze_sources(
        (
            (
                "limits",
                _upload(
                    b"17:38:31.0|LIMIT_USAGE_FOR_NS|(default)|Queries: 100 out of 100\n"
                ),
            ),
        ),
        limit_threshold=1.0,
    )

    assert [finding.code for finding in report.findings] == [
        FindingCode.HIGH_LIMIT_USAGE
    ]


@pytest.mark.parametrize(
    ("source", "error_type", "message"),
    [
        (_upload(b"content", "trace.csv"), UnsupportedLogTypeError, "source-a"),
        (_upload(b"\x81", "trace.log"), LogEncodingError, "source-b"),
    ],
)
def test_ingestion_errors_identify_the_source(
    source: io.BytesIO, error_type: type[Exception], message: str
) -> None:
    with pytest.raises(error_type, match=message):
        analyze_sources(((message, source),))


def test_missing_filename_is_rejected_with_source_context() -> None:
    with pytest.raises(InvalidLogInputError, match="source-c"):
        analyze_sources((("source-c", io.BytesIO(b"content")),))


def test_read_failures_are_typed_and_identify_the_source() -> None:
    class FailingReader:
        name = "failing.log"

        def read(self, size: int = -1) -> bytes:
            raise OSError("simulated failure")

    with pytest.raises(UnreadableLogError, match="source-d"):
        analyze_sources((("source-d", FailingReader()),))


def test_failed_batch_returns_no_partial_report() -> None:
    class FailingReader:
        name = "bad.log"

        def read(self, size: int = -1) -> bytes:
            raise OSError("simulated failure")

    with pytest.raises(UnreadableLogError):
        analyze_sources(
            (
                ("valid", _upload(b"17:38:31.0|EXECUTION_STARTED\n")),
                ("invalid", FailingReader()),
            )
        )


def test_raw_log_content_is_not_added_to_the_resulting_report() -> None:
    report = analyze_sources(
        (("private", _upload(b"PRIVATE_RAW_MARKER|secret payload\n")),)
    )

    assert "PRIVATE_RAW_MARKER" not in report_to_markdown(report)


def test_limit_measurement_block_does_not_continue_into_the_next_source() -> None:
    report = analyze_sources(
        (
            (
                "first",
                _upload(
                    b"10:00:00.1|LIMIT_USAGE_FOR_NS|invented_ns|\n"
                    b"  Queries: 9 out of 10\n"
                ),
            ),
            ("second", _upload(b"  Rows: 9 out of 10\n")),
        )
    )

    assert [item.evidence for item in report.limit_usage.observations] == [
        EvidenceRef("first", 2, 2)
    ]
    assert report.limit_usage.observations[0].header_evidence == EvidenceRef(
        "first", 1, 1
    )
    entry = report.timeline.sources[1].entries[0]
    assert entry.evidence == EvidenceRef("second", 1, 1)
    assert entry.disposition == RecordDisposition.UNSTRUCTURED.value
    assert [finding.evidence for finding in report.findings] == [
        EvidenceRef("first", 2, 2)
    ]
    assert report.findings[0].code is FindingCode.HIGH_LIMIT_USAGE
