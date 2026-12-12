"""Saving and loading sessions, code versions and test results."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.agents.testing_agent import ScenarioReport
from src.db.models import CaseResult, ChatSession, CodeVersion, utcnow
from src.features.code_tools import DebugOutcome
from src.features.converter import ConversionResult
from src.features.follow_up import SAVED_STATUSES, Version
from src.workflow.state import WorkflowState

TITLE_LENGTH = 60
# Only these kinds belong to the follow-up chain of one program
CHAIN_KINDS = ("generate", "follow_up")


def _make_title(request: str) -> str:
    title = " ".join((request or "").split())[:TITLE_LENGTH]
    return title or "Untitled"


def _dump(model) -> str | None:
    return model.model_dump_json() if model is not None else None


# ------------------------------------------------------------------
# Sessions
# ------------------------------------------------------------------
def create_session(db: Session, request: str, language: str) -> ChatSession:
    chat = ChatSession(title=_make_title(request), language=language, base_request=request)
    db.add(chat)
    db.commit()
    db.refresh(chat)
    return chat


def get_session(db: Session, session_id: int) -> ChatSession | None:
    return db.get(ChatSession, session_id)


def list_sessions(db: Session, limit: int = 50) -> list[ChatSession]:
    query = (
        select(ChatSession)
        .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
        .limit(limit)
    )
    return list(db.scalars(query))


def delete_session(db: Session, session_id: int) -> bool:
    chat = db.get(ChatSession, session_id)
    if chat is None:
        return False
    db.delete(chat)  # versions and test results are deleted with it
    db.commit()
    return True


# ------------------------------------------------------------------
# Versions and test results
# ------------------------------------------------------------------
def add_version(
    db: Session,
    session_id: int,
    *,
    kind: str,
    request: str,
    language: str,
    code: str,
    status: str,
    message: str = "",
    source_language: str | None = None,
    input_code: str | None = None,
    explanation=None,
    review=None,
    events: list[str] | None = None,
    debug_attempts: int = 0,
    report: ScenarioReport | None = None,
) -> CodeVersion:
    import json

    chat = db.get(ChatSession, session_id)
    if chat is None:
        raise ValueError(f"Session {session_id} not found")

    last = db.scalar(
        select(func.max(CodeVersion.number)).where(CodeVersion.session_id == session_id)
    )
    version = CodeVersion(
        session_id=session_id,
        number=(last or 0) + 1,
        kind=kind,
        request=request,
        language=language,
        source_language=source_language,
        input_code=input_code,
        code=code,
        status=status,
        message=message,
        explanation_json=_dump(explanation),
        review_json=_dump(review),
        events_json=json.dumps(events or []),
        debug_attempts=debug_attempts,
    )
    if report is not None:
        for r in report.results:
            version.test_results.append(
                CaseResult(
                    name=r.scenario.name,
                    description=r.scenario.description,
                    input_text=r.scenario.input,
                    expected_output=r.scenario.expected_output,
                    actual_output=r.actual_output,
                    stderr=r.stderr,
                    exit_code=r.exit_code,
                    timed_out=r.timed_out,
                    passed=r.passed,
                    error=r.error,
                )
            )

    chat.updated_at = utcnow()
    db.add(version)
    db.commit()
    db.refresh(version)
    return version


def list_versions(db: Session, session_id: int) -> list[CodeVersion]:
    query = (
        select(CodeVersion)
        .where(CodeVersion.session_id == session_id)
        .order_by(CodeVersion.id)
    )
    return list(db.scalars(query))


def get_version(db: Session, version_id: int) -> CodeVersion | None:
    return db.get(CodeVersion, version_id)


# ------------------------------------------------------------------
# Recording the results of the workflow and the tools
# ------------------------------------------------------------------
def record_state(
    db: Session,
    session_id: int,
    state: WorkflowState,
    *,
    kind: str,
    request: str,
    language: str,
) -> CodeVersion | None:
    """Save the final state of a workflow run. Runs that produced no code are not saved."""
    code = state.get("code")
    if not code:
        return None
    return add_version(
        db,
        session_id,
        kind=kind,
        request=request,
        language=language,
        code=code,
        status=state.get("status") or "unknown",
        message=state.get("message", ""),
        explanation=state.get("explanation"),
        review=state.get("review"),
        events=state.get("events"),
        debug_attempts=state.get("debug_attempts", 0),
        report=state.get("report"),
    )


def record_conversion(
    db: Session, session_id: int, result: ConversionResult, *, input_code: str
) -> CodeVersion | None:
    if not result.code:
        return None
    return add_version(
        db,
        session_id,
        kind="convert",
        request=f"Convert {result.source_language} to {result.target_language}",
        language=result.target_language,
        source_language=result.source_language,
        input_code=input_code,
        code=result.code,
        status=result.status,
        message=result.message,
        events=result.events,
        debug_attempts=result.attempts,
        report=result.report,
    )


def record_debug(
    db: Session,
    session_id: int,
    outcome: DebugOutcome,
    *,
    language: str,
    input_code: str,
    problem: str = "",
) -> CodeVersion | None:
    if not outcome.code:
        return None
    return add_version(
        db,
        session_id,
        kind="debug",
        request=problem or "Debug pasted code",
        language=language,
        input_code=input_code,
        code=outcome.code,
        status=outcome.status,
        message=outcome.message,
        events=outcome.events,
        debug_attempts=len(outcome.diagnoses),
    )


# ------------------------------------------------------------------
# Restoring a conversation, and undo
# ------------------------------------------------------------------
def _chain_rows(db: Session, session_id: int) -> list[CodeVersion]:
    query = (
        select(CodeVersion)
        .where(
            CodeVersion.session_id == session_id,
            CodeVersion.kind.in_(CHAIN_KINDS),
            CodeVersion.status.in_(sorted(SAVED_STATUSES)),
            CodeVersion.is_active.is_(True),
        )
        .order_by(CodeVersion.id)
    )
    return list(db.scalars(query))


def restorable_versions(db: Session, session_id: int) -> list[Version]:
    """The versions a CodingSession needs to continue this conversation."""
    return [
        Version(
            number=index,
            code=row.code,
            status=row.status,
            message=row.message,
            change=row.request if row.kind == "follow_up" else None,
        )
        for index, row in enumerate(_chain_rows(db, session_id), start=1)
    ]


def undo_latest(db: Session, session_id: int) -> bool:
    """Deactivate the newest version. The first version cannot be undone."""
    rows = _chain_rows(db, session_id)
    if len(rows) <= 1:
        return False
    rows[-1].is_active = False
    db.commit()
    return True