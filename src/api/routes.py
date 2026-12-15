from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import sessionmaker

from src.api.deps import (
    ToolKit,
    get_conversion_dep,
    get_factory,
    get_pipeline_dep,
    get_toolkit,
)
from src.api.schemas import (
    ConvertRequest,
    DebugRequest,
    ExplainRequest,
    ExplainResponse,
    FollowUpRequest,
    GenerateRequest,
    HealthResponse,
    ReviewResponse,
    RunResponse,
    SessionDetail,
    SessionSummary,
    UndoResponse,
)
from src.api.service import (
    conversion_to_response,
    debug_to_response,
    explanation_out,
    review_out,
    run_job,
    run_slot,
    state_to_response,
    version_out,
)
from src.config import settings
from src.db import crud
from src.features.code_tools import debug_code, explain_code, review_code
from src.features.converter import ConversionPipeline
from src.features.follow_up import CodingSession
from src.llm.client import check_llm
from src.sandbox.executor import check_sandbox
from src.sandbox.languages import LANGUAGES, UnsupportedLanguageError, get_language, normalize_language
from src.workflow.graph import Pipeline

router = APIRouter()

RECORDED_DEBUG = {"fixed", "unverified", "failed"}


def _require_session(factory: sessionmaker, session_id: int | None) -> None:
    if session_id is None:
        return
    with factory() as db:
        if crud.get_session(db, session_id) is None:
            raise HTTPException(status_code=404, detail="Session not found")


# ------------------------------------------------------------------
# Status
# ------------------------------------------------------------------
@router.get("/health", response_model=HealthResponse, tags=["status"])
def health():
    """Is the LLM reachable, is the model installed, and can the sandbox run code?"""
    llm_ok, llm_message = check_llm()
    sandbox_ok, sandbox_message = check_sandbox()
    return HealthResponse(
        status="ok" if llm_ok and sandbox_ok else "degraded",
        llm_model=settings.model_name,
        llm_ok=llm_ok,
        llm_message=llm_message,
        sandbox_ok=sandbox_ok,
        sandbox_message=sandbox_message,
    )


@router.get("/languages", response_model=list[str], tags=["status"])
def languages():
    return sorted(LANGUAGES)


# ------------------------------------------------------------------
# Generate, follow-up, undo
# ------------------------------------------------------------------
@router.post("/generate", response_model=RunResponse, tags=["workflow"])
def generate(
    body: GenerateRequest,
    stream: bool = Query(False, description="Send live progress as one JSON line per event"),
    pipeline=Depends(get_pipeline_dep),
    factory: sessionmaker = Depends(get_factory),
):
    """Natural language to tested code: analyze, write tests, generate, review, test, debug, explain."""

    def work(on_event):
        try:
            language = get_language(body.language).name
        except UnsupportedLanguageError as exc:
            return RunResponse(kind="generate", status="invalid", message=str(exc), language=body.language)

        state = CodingSession(pipeline).start(body.request, language, on_event=on_event)
        session_id = version_id = None
        if state.get("code"):  # nothing is stored for rejected or unclear requests
            with factory() as db:
                chat = crud.create_session(db, body.request, language)
                version = crud.record_state(
                    db, chat.id, state, kind="generate", request=body.request, language=language
                )
                session_id, version_id = chat.id, version.id
        return state_to_response(
            state, kind="generate", language=language, session_id=session_id, version_id=version_id
        )

    return run_job(work, stream)


@router.post("/sessions/{session_id}/follow-up", response_model=RunResponse, tags=["workflow"])
def follow_up(
    session_id: int,
    body: FollowUpRequest,
    stream: bool = Query(False),
    pipeline=Depends(get_pipeline_dep),
    factory: sessionmaker = Depends(get_factory),
):
    """Change the current program with a plain-English instruction."""
    with factory() as db:
        chat = crud.get_session(db, session_id)
        if chat is None:
            raise HTTPException(status_code=404, detail="Session not found")
        base_request, language = chat.base_request, chat.language
        versions = crud.restorable_versions(db, session_id)

    def work(on_event):
        coding = CodingSession(pipeline)
        coding.restore(base_request, language, versions)
        state = coding.follow_up(body.change, on_event=on_event)
        version_id = None
        if state.get("code"):
            with factory() as db:
                version = crud.record_state(
                    db, session_id, state, kind="follow_up",
                    request=body.change.strip(), language=language,
                )
                version_id = version.id
        return state_to_response(
            state, kind="follow_up", language=language, session_id=session_id, version_id=version_id
        )

    return run_job(work, stream)


@router.post("/sessions/{session_id}/undo", response_model=UndoResponse, tags=["workflow"])
def undo(session_id: int, factory: sessionmaker = Depends(get_factory)):
    """Go back to the previous version (the history keeps the undone one)."""
    with factory() as db:
        if crud.get_session(db, session_id) is None:
            raise HTTPException(status_code=404, detail="Session not found")
        undone = crud.undo_latest(db, session_id)
        versions = crud.restorable_versions(db, session_id)
    current = versions[-1] if versions else None
    return UndoResponse(
        session_id=session_id,
        undone=undone,
        current_version=current.number if current else None,
        code=current.code if current else "",
    )


# ------------------------------------------------------------------
# History
# ------------------------------------------------------------------
@router.get("/sessions", response_model=list[SessionSummary], tags=["history"])
def list_sessions(
    limit: int = Query(50, ge=1, le=200), factory: sessionmaker = Depends(get_factory)
):
    with factory() as db:
        return [
            SessionSummary(
                id=chat.id,
                title=chat.title,
                language=chat.language,
                created_at=chat.created_at,
                updated_at=chat.updated_at,
                version_count=len(chat.versions),
            )
            for chat in crud.list_sessions(db, limit)
        ]


@router.get("/sessions/{session_id}", response_model=SessionDetail, tags=["history"])
def get_session(session_id: int, factory: sessionmaker = Depends(get_factory)):
    with factory() as db:
        chat = crud.get_session(db, session_id)
        if chat is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return SessionDetail(
            id=chat.id,
            title=chat.title,
            language=chat.language,
            base_request=chat.base_request,
            created_at=chat.created_at,
            updated_at=chat.updated_at,
            versions=[version_out(v) for v in crud.list_versions(db, session_id)],
        )


@router.delete("/sessions/{session_id}", status_code=204, tags=["history"])
def delete_session(session_id: int, factory: sessionmaker = Depends(get_factory)):
    with factory() as db:
        if not crud.delete_session(db, session_id):
            raise HTTPException(status_code=404, detail="Session not found")


# ------------------------------------------------------------------
# Tools for pasted code
# ------------------------------------------------------------------
@router.post("/convert", response_model=RunResponse, tags=["code tools"])
def convert(
    body: ConvertRequest,
    stream: bool = Query(False),
    converter: ConversionPipeline = Depends(get_conversion_dep),
    factory: sessionmaker = Depends(get_factory),
):
    """Convert code to another language and verify it prints the same output as the original."""
    _require_session(factory, body.session_id)

    def work(on_event):
        result = converter.convert(
            body.source_language, body.target_language, body.code, on_event=on_event
        )
        session_id = version_id = None
        if result.code:
            with factory() as db:
                session_id = body.session_id
                if session_id is None:
                    title = f"Convert {result.source_language} to {result.target_language}"
                    session_id = crud.create_session(db, title, result.target_language).id
                version = crud.record_conversion(db, session_id, result, input_code=body.code)
                version_id = version.id
        return conversion_to_response(result, session_id, version_id)

    return run_job(work, stream)


@router.post("/explain", response_model=ExplainResponse, tags=["code tools"])
def explain(body: ExplainRequest, kit: ToolKit = Depends(get_toolkit)):
    """Step-by-step explanation, estimated time and space complexity, and optimization ideas."""
    with run_slot():
        result = explain_code(body.language, body.code, body.description, explainer=kit.explainer)
    return ExplainResponse(
        status=result.status,
        message=result.message,
        explanation=explanation_out(result.explanation),
    )


@router.post("/review", response_model=ReviewResponse, tags=["code tools"])
def review(body: ExplainRequest, kit: ToolKit = Depends(get_toolkit)):
    """Review code for logic, syntax, readability and quality problems (advice only)."""
    with run_slot():
        result = review_code(body.language, body.code, body.description, reviewer=kit.reviewer)
    return ReviewResponse(
        status=result.status, message=result.message, review=review_out(result.review)
    )


@router.post("/debug", response_model=RunResponse, tags=["code tools"])
def debug(
    body: DebugRequest,
    stream: bool = Query(False),
    kit: ToolKit = Depends(get_toolkit),
    factory: sessionmaker = Depends(get_factory),
):
    """Find what is wrong with pasted code, fix it, and run the fix to check it."""
    _require_session(factory, body.session_id)

    def work(on_event):
        outcome = debug_code(
            body.language,
            body.code,
            problem=body.problem,
            sample_input=body.sample_input,
            expected_output=body.expected_output,
            debugger=kit.debugger,
            tester=kit.tester,
            runner=kit.runner,
            sandbox_check=kit.sandbox_check,
            on_event=on_event,
        )
        language = normalize_language(body.language)
        session_id = version_id = None
        if outcome.status in RECORDED_DEBUG and outcome.code:
            with factory() as db:
                session_id = body.session_id
                if session_id is None:
                    title = f"Debug: {body.problem.strip() or 'pasted code'}"
                    session_id = crud.create_session(db, title, language).id
                version = crud.record_debug(
                    db, session_id, outcome,
                    language=language, input_code=body.code, problem=body.problem,
                )
                version_id = version.id
        return debug_to_response(outcome, language, session_id, version_id)

    return run_job(work, stream)