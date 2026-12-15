"""Turns results into API responses, and runs long jobs (optionally streaming progress)."""

import json
import queue
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.agents.code_reviewer import ReviewResult
from src.agents.explanation_agent import ExplanationResult
from src.agents.testing_agent import ScenarioReport
from src.api.schemas import (
    CaseOut,
    ExplanationOut,
    IssueOut,
    ReviewOut,
    RunResponse,
    VersionOut,
)
from src.db.models import CodeVersion
from src.features.code_tools import DebugOutcome
from src.features.converter import ConversionResult
from src.utils.logger import get_logger

log = get_logger("api")

MAX_PARALLEL_RUNS = 2  # protects the GPU and Docker on a laptop
PING_SECONDS = 15      # keeps a streaming connection alive during long LLM calls
_SLOTS = threading.BoundedSemaphore(MAX_PARALLEL_RUNS)


@contextmanager
def run_slot():
    """Wait for a free slot, so only a few heavy jobs run at the same time."""
    with _SLOTS:
        yield


# ------------------------------------------------------------------
# Converting results into response models
# ------------------------------------------------------------------
def cases_from_report(report: ScenarioReport | None) -> list[CaseOut]:
    if report is None:
        return []
    return [
        CaseOut(
            name=r.scenario.name,
            description=r.scenario.description,
            input=r.scenario.input,
            expected_output=r.scenario.expected_output,
            actual_output=r.actual_output,
            stderr=r.stderr,
            passed=r.passed,
            timed_out=r.timed_out,
        )
        for r in report.results
    ]


def review_out(review: ReviewResult | None) -> ReviewOut | None:
    if review is None:
        return None
    return ReviewOut(
        summary=review.summary,
        issues=[IssueOut(**issue.model_dump()) for issue in review.issues],
        needs_revision=review.needs_revision,
    )


def explanation_out(explanation: ExplanationResult | None) -> ExplanationOut | None:
    if explanation is None:
        return None
    return ExplanationOut(**explanation.model_dump(), markdown=explanation.to_markdown())


def state_to_response(
    state: dict,
    *,
    kind: str,
    language: str,
    session_id: int | None = None,
    version_id: int | None = None,
) -> RunResponse:
    return RunResponse(
        kind=kind,
        status=state.get("status") or "unknown",
        message=state.get("message", ""),
        session_id=session_id,
        version_id=version_id,
        language=language,
        code=state.get("code", ""),
        events=list(state.get("events", [])),
        debug_attempts=state.get("debug_attempts", 0),
        tests=cases_from_report(state.get("report")),
        review=review_out(state.get("review")),
        explanation=explanation_out(state.get("explanation")),
    )


def conversion_to_response(
    result: ConversionResult, session_id: int | None, version_id: int | None
) -> RunResponse:
    return RunResponse(
        kind="convert",
        status=result.status,
        message=result.message,
        session_id=session_id,
        version_id=version_id,
        language=result.target_language,
        source_language=result.source_language or None,
        code=result.code,
        events=list(result.events),
        debug_attempts=result.attempts,
        tests=cases_from_report(result.report),
    )


def debug_to_response(
    outcome: DebugOutcome, language: str, session_id: int | None, version_id: int | None
) -> RunResponse:
    return RunResponse(
        kind="debug",
        status=outcome.status,
        message=outcome.message,
        session_id=session_id,
        version_id=version_id,
        language=language,
        code=outcome.code,
        events=list(outcome.events),
        debug_attempts=len(outcome.diagnoses),
    )


def version_out(v: CodeVersion) -> VersionOut:
    explanation = ExplanationResult.model_validate(v.explanation_data) if v.explanation_data else None
    review = ReviewResult.model_validate(v.review_data) if v.review_data else None
    return VersionOut(
        id=v.id,
        number=v.number,
        kind=v.kind,
        request=v.request,
        language=v.language,
        source_language=v.source_language,
        status=v.status,
        message=v.message,
        code=v.code,
        events=v.events,
        debug_attempts=v.debug_attempts,
        is_active=v.is_active,
        created_at=v.created_at,
        tests=[
            CaseOut(
                name=t.name,
                description=t.description,
                input=t.input_text,
                expected_output=t.expected_output,
                actual_output=t.actual_output,
                stderr=t.stderr,
                passed=t.passed,
                timed_out=t.timed_out,
            )
            for t in v.test_results
        ],
        review=review_out(review),
        explanation=explanation_out(explanation),
    )


# ------------------------------------------------------------------
# Running a long job, with or without live progress
# ------------------------------------------------------------------
def _ndjson(work: Callable[[Callable[[str], None]], BaseModel]) -> Iterator[str]:
    messages: queue.Queue = queue.Queue()
    finished = object()

    def target() -> None:
        try:
            with run_slot():
                result = work(lambda text: messages.put({"type": "event", "text": text}))
            messages.put({"type": "result", "data": result.model_dump(mode="json")})
        except Exception:
            log.exception("streamed job failed")
            messages.put(
                {"type": "error", "message": "The request failed unexpectedly. See the server log."}
            )
        finally:
            messages.put(finished)

    threading.Thread(target=target, daemon=True).start()

    while True:
        try:
            item = messages.get(timeout=PING_SECONDS)
        except queue.Empty:
            yield json.dumps({"type": "ping"}) + "\n"
            continue
        if item is finished:
            break
        yield json.dumps(item) + "\n"


def run_job(work: Callable[[Callable[[str], None]], BaseModel], stream: bool):
    """Run `work(on_event)`. With stream=True, send one JSON line per event, then the result."""
    if not stream:
        with run_slot():
            return work(lambda _text: None)
    return StreamingResponse(_ndjson(work), media_type="application/x-ndjson")