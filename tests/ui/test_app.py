from __future__ import annotations

from pathlib import Path

import pytest

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

# A hang guard only; the 3-second default is too short for a cold first run.
APP_TIMEOUT_SECONDS = 30


def test_app_loads_with_initial_empty_state() -> None:
    app_path = Path(__file__).parents[2] / "app.py"

    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()

    assert not app.exception
    assert app.title[0].value == "Salesforce Automation Trace Analyzer"
    assert app.file_uploader
    assert app.button[0].label == "Analyze"
    assert any(
        item.value == "Upload one or more files, then select Analyze to view a report."
        for item in app.markdown
    )


def test_app_renders_report_exports_and_clear_behavior() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()

    app.file_uploader[0].upload(
        "trace.log", b"17:38:31.0|FATAL_ERROR|failure detail\n", "text/plain"
    ).run()
    app.button[0].click().run()

    assert not app.exception
    assert [button.label for button in app.download_button] == [
        "Download JSON report",
        "Download Markdown report",
    ]
    assert [metric.label for metric in app.metric] == [
        "Sources",
        "Records",
        "Interpreted events",
        "Findings",
    ]
    assert "Code: EXPLICIT_FATAL_ERROR" in [item.value for item in app.text]
    assert "Evidence: upload-1 lines 1-1" in [item.value for item in app.text]

    app.button[1].click().run()

    assert not app.exception
    assert not app.download_button
    assert any(
        item.value == "Upload one or more files, then select Analyze to view a report."
        for item in app.markdown
    )


def test_threshold_change_invalidates_existing_report() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()

    app.file_uploader[0].upload(
        "limits.log",
        b"17:38:31.0|LIMIT_USAGE_FOR_NS|(default)|Queries: 80 out of 100\n",
        "text/plain",
    ).run()
    app.button[0].click().run()
    assert app.download_button

    app.number_input[0].set_value(1.0).run()

    assert not app.download_button
    assert any(
        item.value == "Upload one or more files, then select Analyze to view a report."
        for item in app.markdown
    )


def test_same_filename_with_different_content_invalidates_existing_report() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()

    app.file_uploader[0].upload(
        "same.log", b"17:38:31.0|EXECUTION_STARTED\n", "text/plain"
    ).run()
    app.button[0].click().run()
    assert app.download_button

    app.file_uploader[0].upload(
        "same.log", b"17:38:31.0|FATAL_ERROR|changed\n", "text/plain"
    ).run()

    assert not app.download_button
    assert any(
        item.value == "Upload one or more files, then select Analyze to view a report."
        for item in app.markdown
    )


def test_reordered_uploaded_files_invalidate_existing_report() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    uploader = app.file_uploader[0]
    uploader.upload("first.log", b"first\n").upload("second.log", b"second\n").run()
    app.button[0].click().run()
    assert app.download_button

    uploader.clear().upload("second.log", b"second\n").upload(
        "first.log", b"first\n"
    ).run()

    assert not app.download_button
    assert any(
        item.value == "Upload one or more files, then select Analyze to view a report."
        for item in app.markdown
    )


def test_multiple_uploaded_files_are_analyzed_in_upload_order() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    uploader = app.file_uploader[0]
    uploader.upload("first.log", b"first\n").upload(
        "second.log", b"second\n"
    ).run()
    app.button[0].click().run()

    assert not app.exception
    assert any(metric.value == "2" for metric in app.metric if metric.label == "Sources")
    text_values = [item.value for item in app.text]
    assert "Source: upload-1 | Filename: first.log" in text_values
    assert "Source: upload-2 | Filename: second.log" in text_values


def test_ingestion_error_is_rendered_as_literal_text() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    malicious_filename = "**bold**_[link](https://example.com)_<script>alert(1)</script>.log"
    app.file_uploader[0].upload(malicious_filename, b"\x81").run()
    app.button[0].click().run()

    assert not app.exception
    assert [item.value for item in app.error] == [
        "Analysis could not be completed."
    ]
    assert any(
        malicious_filename in item.value
        for item in app.text
    )


def test_app_renders_structured_synchronous_details_as_plain_text() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    app.file_uploader[0].upload(
        "details.log",
        (
            b"17:38:31.0|CODE_UNIT_STARTED|[EXTERNAL]|Account trigger|__sfdc_trigger/AccountTrigger\n"
            b"17:38:31.1|FLOW_ELEMENT_BEGIN|301|Assignment|Set Status\n"
            b"17:38:31.2|SOQL_EXECUTE_BEGIN|[1]|Aggregations:1|SELECT Id FROM Account\n"
        ),
        "text/plain",
    ).run()
    app.button[0].click().run()

    text_values = [item.value for item in app.text]
    assert any("code_unit=Account trigger" in value for value in text_values)
    assert any("element_name=Set Status" in value for value in text_values)
    assert any("aggregations=1" in value for value in text_values)
    assert "Query/source: SELECT Id FROM Account" in text_values


def test_app_shows_limit_block_measurements_with_their_namespace() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    app.file_uploader[0].upload(
        "block.log",
        (
            b"10:00:00.1|LIMIT_USAGE_FOR_NS|invented_ns|\n"
            b"  Number of SOQL queries: 90 out of 100\n"
        ),
        "text/plain",
    ).run()
    app.button[0].click().run()

    assert not app.exception
    text_values = [item.value for item in app.text]
    assert (
        "Number of SOQL queries | used: 90 | limit: 100 | "
        "namespace: invented_ns | upload-1 lines 2-2"
    ) in text_values
    assert "Code: HIGH_LIMIT_USAGE" in text_values
    assert "Evidence: upload-1 lines 2-2" in text_values
    assert any(
        value.startswith("Lines 2-2 | LIMIT_MEASUREMENT | unknown")
        for value in text_values
    )


def test_app_states_when_there_are_no_limit_observations() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    app.file_uploader[0].upload(
        "empty.log",
        b"10:00:00.1|LIMIT_USAGE_FOR_NS|(default)|\n",
        "text/plain",
    ).run()
    app.button[0].click().run()

    assert not app.exception
    assert "No governor-limit observations found." in [
        item.value for item in app.text
    ]


def test_app_reports_over_long_numbers_instead_of_failing() -> None:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    app.file_uploader[0].upload(
        "long.log",
        (
            "10:00:00.1 (" + "7" * 5000 + ")|EXECUTION_STARTED\n"
            "10:00:00.2|TESTING_LIMITS|Queries: " + "7" * 400 + " out of 1\n"
        ).encode(),
        "text/plain",
    ).run()
    app.button[0].click().run()

    assert not app.exception
    assert not app.error
    text_values = [item.value for item in app.text]
    assert "Code: PARSER_DIAGNOSTIC" in text_values
    assert any("INVALID_ELAPSED_TIME" in value for value in text_values)
    assert any("LIMIT_VALUE_TOO_LARGE" in value for value in text_values)
    assert "Queries | used: unknown | limit: 1 | upload-1 lines 2-2" in text_values


def _analyze(content: bytes) -> AppTest:
    app_path = Path(__file__).parents[2] / "app.py"
    app = AppTest.from_file(str(app_path), default_timeout=APP_TIMEOUT_SECONDS).run()
    app.file_uploader[0].upload("triage.log", content, "text/plain").run()
    app.button[0].click().run()
    assert not app.exception
    return app


def _summary_expander_count() -> int:
    """Count the expanders a report draws when it has no findings."""

    return len(_analyze(b"10:00:00.1|EXECUTION_STARTED\n").expander)


def test_app_groups_parser_diagnostics_after_other_findings() -> None:
    content = (
        b"10:00:00.1|HEAP_ALLOCATE|[1]|Bytes:8\n" * 1000
        + b"10:00:00.2|EXCEPTION_THROWN|[1]|System.X: y\n"
    )

    app = _analyze(content)

    assert len(app.expander) == _summary_expander_count() + 1 + 1
    labels = [expander.label for expander in app.expander]
    assert labels[:2] == [
        "Finding 1: EXPLICIT_EXCEPTION",
        "Group 1: WARNING, 1000 occurrences",
    ]
    assert not any("HEAP" in label for label in labels)
    group = [item.value for item in app.expander[1].text]
    assert "Code: PARSER_DIAGNOSTIC" in group
    assert "Source: upload-1" in group
    assert "Severity: WARNING" in group
    assert "Evidence status: OBSERVED" in group
    assert "Occurrences: 1000" in group
    assert "Lines:\n1-1000" in group
    assert any("HEAP_ALLOCATE" in value for value in group)
    assert "Findings" in [metric.label for metric in app.metric]
    assert "1001" in [metric.value for metric in app.metric]


def test_app_shows_one_expander_per_group_when_there_are_no_other_findings() -> None:
    app = _analyze(
        b"10:00:00.1|NEW_ONE|a\nplain\n10:00:00.1|NEW_TWO|b\n10:00:00.1|NEW_ONE|c\n"
    )

    assert len(app.expander) == _summary_expander_count() + 2
    assert [expander.label for expander in app.expander][:2] == [
        "Group 1: WARNING, 2 occurrences",
        "Group 2: WARNING, 1 occurrence",
    ]
    assert "Lines:\n1, 4" in [item.value for item in app.expander[0].text]
    assert "No findings other than parser diagnostics." in [
        item.value for item in app.markdown
    ]
