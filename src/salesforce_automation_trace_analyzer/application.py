"""Application-level orchestration for local trace analysis."""

from __future__ import annotations

import os
from collections.abc import Sequence

from .ingestion import IngestionError, LogSource, ingest_log
from .interpretation import interpret_trace
from .models import AnalysisReport, SourceIdentity
from .parsing import parse_log
from .reporting import build_report


def analyze_sources(
    sources: Sequence[tuple[str, LogSource]], *, limit_threshold: float = 0.80
) -> AnalysisReport:
    """Run the complete local analysis pipeline for caller-identified sources.

    The source ID is used for evidence references and must be unique when the
    existing report contract is applied. File-like inputs use their ``name``
    attribute as the ingestion filename; paths use their own filename.
    """

    traces = []
    for source_id, source in sources:
        filename = None
        if not isinstance(source, (str, os.PathLike)):
            filename = getattr(source, "name", None)
        try:
            ingested = ingest_log(source, filename=filename)
        except IngestionError as exc:
            raise type(exc)(
                f"{_source_context(source_id, source)}: {exc}"
            ) from exc

        parsed = parse_log(ingested)
        interpreted = interpret_trace(
            parsed,
            source=SourceIdentity(source_id, ingested.metadata.filename),
        )
        traces.append(interpreted)

    return build_report(tuple(traces), limit_threshold=limit_threshold)


def _source_context(source_id: str, source: LogSource) -> str:
    if isinstance(source, (str, os.PathLike)):
        filename = os.fspath(source)
    else:
        filename = getattr(source, "name", None)
    if filename:
        return f"{source_id} ({filename})"
    return source_id
