from datetime import datetime

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from src.agents.code_reviewer import ReviewResult
from src.agents.explanation_agent import ExplanationResult
from src.db import crud
from src.db.database import init_db, make_engine
from src.db.models import CaseResult, CodeVersion
from src.features.code_tools import DebugOutcome
from src.features.converter import ConversionResult
from src.features.follow_up import CodingSession
from tests.test_workflow import make_report


@pytest.fixture
def db():
    engine = make_engine("sqlite://")  # a fresh, empty database in memory
    init_db(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def add(db, chat, *, kind="generate", status="passed", code="code", request="req", **extra):
    return crud.add_version(
        db, chat.id, kind=kind, request=request, language="python",
        code=code, status=status, **extra,
    )


def test_tables_are_created(db):
    tables = set(inspect(db.get_bind()).get_table_names())
    assert {"sessions", "code_versions", "test_results"} <= tables


def test_create_session_cleans_the_title(db):
    request = "  write a   program\nthat sorts  "
    chat = crud.create_session(db, request, "python")
    assert chat.title == "write a program that sorts"
    assert chat.language == "python"
    assert chat.base_request == request


def test_long_title_is_shortened(db):
    assert len(crud.create_session(db, "x" * 200, "python").title) == 60


def test_version_numbers_increase(db):
    chat = crud.create_session(db, "task", "python")
    assert add(db, chat).number == 1
    assert add(db, chat).number == 2


def test_test_results_are_stored(db):
    chat = crud.create_session(db, "task", "python")
    version = add(db, chat, report=make_report([True, False]))
    assert [t.name for t in version.test_results] == ["a", "b"]
    assert [t.passed for t in version.test_results] == [True, False]


def test_json_fields_round_trip(db):
    chat = crud.create_session(db, "task", "python")
    version = add(
        db, chat,
        explanation=ExplanationResult(overview="hi"),
        review=ReviewResult(summary="ok"),
        events=["one", "two"],
    )
    assert version.explanation_data["overview"] == "hi"
    assert version.review_data["summary"] == "ok"
    assert version.events == ["one", "two"]


def test_unknown_session_is_rejected(db):
    with pytest.raises(ValueError):
        crud.add_version(
            db, 999, kind="generate", request="r", language="python", code="c", status="passed"
        )


def test_sessions_are_listed_newest_first(db):
    first = crud.create_session(db, "first", "python")
    second = crud.create_session(db, "second", "python")
    assert [c.id for c in crud.list_sessions(db)] == [second.id, first.id]


def test_new_version_updates_session_time(db):
    chat = crud.create_session(db, "task", "python")
    old = datetime(2020, 1, 1)
    chat.updated_at = old
    db.commit()
    add(db, chat)
    assert crud.get_session(db, chat.id).updated_at > old


def test_deleting_a_session_removes_everything(db):
    chat = crud.create_session(db, "task", "python")
    add(db, chat, report=make_report([True, True]))
    assert crud.delete_session(db, chat.id) is True
    assert db.scalar(select(func.count()).select_from(CodeVersion)) == 0
    assert db.scalar(select(func.count()).select_from(CaseResult)) == 0


def test_missing_session(db):
    assert crud.get_session(db, 123) is None
    assert crud.delete_session(db, 123) is False


def test_restorable_versions_skip_failed_runs(db):
    chat = crud.create_session(db, "base", "python")
    add(db, chat, kind="generate", code="v1", request="base")
    add(db, chat, kind="follow_up", status="failed", code="bad", request="broken change")
    add(db, chat, kind="follow_up", code="v2", request="second change")
    versions = crud.restorable_versions(db, chat.id)
    assert [v.code for v in versions] == ["v1", "v2"]
    assert [v.number for v in versions] == [1, 2]
    assert versions[0].change is None
    assert versions[1].change == "second change"


def test_other_kinds_are_not_restorable(db):
    chat = crud.create_session(db, "base", "python")
    add(db, chat, kind="generate", code="v1")
    add(db, chat, kind="convert", code="js code")
    add(db, chat, kind="debug", code="fixed code")
    assert [v.code for v in crud.restorable_versions(db, chat.id)] == ["v1"]


def test_undo_deactivates_the_latest_version(db):
    chat = crud.create_session(db, "base", "python")
    add(db, chat, code="v1")
    add(db, chat, kind="follow_up", code="v2")
    assert crud.undo_latest(db, chat.id) is True
    assert [v.code for v in crud.restorable_versions(db, chat.id)] == ["v1"]
    assert len(crud.list_versions(db, chat.id)) == 2  # the history keeps both


def test_undo_keeps_the_first_version(db):
    chat = crud.create_session(db, "base", "python")
    add(db, chat, code="v1")
    assert crud.undo_latest(db, chat.id) is False
    assert len(crud.restorable_versions(db, chat.id)) == 1


def test_record_state_skips_runs_without_code(db):
    chat = crud.create_session(db, "task", "python")
    state = {"status": "needs_clarification", "message": "Which task?"}
    assert crud.record_state(
        db, chat.id, state, kind="generate", request="task", language="python"
    ) is None
    assert crud.list_versions(db, chat.id) == []


def test_record_state_stores_a_workflow_run(db):
    chat = crud.create_session(db, "task", "python")
    state = {
        "code": "print(1)",
        "status": "passed",
        "message": "All tests passed",
        "events": ["a", "b"],
        "debug_attempts": 2,
        "report": make_report([True, True]),
        "explanation": ExplanationResult(overview="o"),
    }
    version = crud.record_state(
        db, chat.id, state, kind="generate", request="task", language="python"
    )
    assert version.status == "passed"
    assert version.debug_attempts == 2
    assert version.events == ["a", "b"]
    assert len(version.test_results) == 2
    assert version.explanation_data["overview"] == "o"


def test_record_conversion(db):
    chat = crud.create_session(db, "task", "python")
    result = ConversionResult(
        status="verified",
        message="ok",
        source_language="python",
        target_language="javascript",
        code="js code",
        report=make_report([True, True]),
        attempts=1,
        events=["x"],
    )
    version = crud.record_conversion(db, chat.id, result, input_code="py code")
    assert version.kind == "convert"
    assert version.language == "javascript"
    assert version.source_language == "python"
    assert version.input_code == "py code"
    assert len(version.test_results) == 2


def test_record_debug(db):
    chat = crud.create_session(db, "task", "python")
    outcome = DebugOutcome(status="fixed", message="ok", code="fixed code", diagnoses=["d"])
    version = crud.record_debug(
        db, chat.id, outcome, language="python", input_code="broken", problem="it crashes"
    )
    assert version.kind == "debug"
    assert version.request == "it crashes"
    assert version.input_code == "broken"
    assert version.debug_attempts == 1


def test_restore_into_a_coding_session(db):
    chat = crud.create_session(db, "base task", "python")
    add(db, chat, kind="generate", code="v1", request="base task")
    add(db, chat, kind="follow_up", code="v2", request="more")
    session = CodingSession(pipeline=object())
    session.restore(chat.base_request, chat.language, crud.restorable_versions(db, chat.id))
    assert session.current.code == "v2"
    assert session.changes == ["more"]
    assert session.language == "python"