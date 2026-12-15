import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from src.agents.requirement_analyzer import Requirements
from src.api import routes
from src.api.deps import ToolKit, get_conversion_dep, get_factory, get_pipeline_dep, get_toolkit
from src.api.main import app
from src.db.database import init_db, make_engine
from tests.test_code_tools import FakeExplainer, FakeReviewer, GoodTester, good_runner
from tests.test_code_tools import ScriptedDebugger as ToolDebugger
from tests.test_converter import FakeConverter
from tests.test_converter import make_pipeline as make_conversion_pipeline
from tests.test_follow_up import RecordingGenerator
from tests.test_workflow import FakeAnalyzer, FakeDebugger, FakeGenerator, make_pipeline

GENERATE = {"request": "do something useful", "language": "python"}


def default_kit() -> ToolKit:
    return ToolKit(
        explainer=FakeExplainer(),
        reviewer=FakeReviewer(),
        debugger=ToolDebugger(),
        tester=GoodTester(),
        runner=good_runner,
        sandbox_check=lambda: (True, ""),
    )


@pytest.fixture
def make_client():
    engine = make_engine("sqlite://")  # a fresh in-memory database
    init_db(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def build(pipeline=None, conversion=None, toolkit=None) -> TestClient:
        chosen_pipeline = pipeline or make_pipeline(
            generator=RecordingGenerator(["FIXED v1", "FIXED v2", "FIXED v3"])
        )
        app.dependency_overrides[get_factory] = lambda: factory
        app.dependency_overrides[get_pipeline_dep] = lambda: chosen_pipeline
        app.dependency_overrides[get_conversion_dep] = lambda: (
            conversion or make_conversion_pipeline(converter=FakeConverter("GOOD"))
        )
        app.dependency_overrides[get_toolkit] = lambda: toolkit or default_kit()
        return TestClient(app)  # not used as a context manager, so no startup code runs

    yield build
    app.dependency_overrides.clear()
    engine.dispose()


def create_session(client) -> int:
    return client.post("/generate", json=GENERATE).json()["session_id"]


# ---------------- status ----------------
def test_health_reports_sandbox_and_model(make_client, monkeypatch):
    monkeypatch.setattr(routes, "check_sandbox", lambda: (True, ""))
    monkeypatch.setattr(routes, "check_llm", lambda: (False, "Cannot reach Ollama."))
    body = make_client().get("/health").json()
    assert body["status"] == "degraded"
    assert body["sandbox_ok"] is True and body["llm_ok"] is False
    assert body["llm_message"] == "Cannot reach Ollama."


def test_languages(make_client):
    assert make_client().get("/languages").json() == ["c", "cpp", "java", "javascript", "python"]


# ---------------- generate ----------------
def test_generate_returns_code_and_stores_the_session(make_client):
    body = make_client().post("/generate", json=GENERATE).json()
    assert body["status"] == "passed"
    assert body["code"] == "FIXED v1"
    assert body["session_id"] is not None and body["version_id"] is not None
    assert len(body["tests"]) == 2
    assert body["explanation"]["overview"] == "ok"


def test_ambiguous_request_is_not_stored(make_client):
    reqs = Requirements(status="needs_clarification", clarifying_question="Which task?")
    client = make_client(pipeline=make_pipeline(analyzer=FakeAnalyzer(reqs)))
    body = client.post("/generate", json={"request": "make a program", "language": "python"}).json()
    assert body["status"] == "needs_clarification"
    assert body["message"] == "Which task?"
    assert body["session_id"] is None
    assert client.get("/sessions").json() == []


def test_unsupported_language_is_rejected_without_running_anything(make_client):
    body = make_client().post(
        "/generate", json={"request": "do something useful", "language": "cobol"}
    ).json()
    assert body["status"] == "invalid"
    assert "cobol" in body["message"].lower()


def test_language_alias_is_normalised(make_client):
    body = make_client().post(
        "/generate", json={"request": "do something useful", "language": "py"}
    ).json()
    assert body["language"] == "python"


def test_empty_request_is_a_validation_error(make_client):
    response = make_client().post("/generate", json={"request": "", "language": "python"})
    assert response.status_code == 422


# ---------------- follow-up and undo ----------------
def test_follow_up_adds_a_version(make_client):
    client = make_client()
    session_id = create_session(client)
    response = client.post(
        f"/sessions/{session_id}/follow-up", json={"change": "also handle negative numbers"}
    )
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "passed" and body["code"] == "FIXED v2"
    detail = client.get(f"/sessions/{session_id}").json()
    assert [v["number"] for v in detail["versions"]] == [1, 2]
    assert [v["kind"] for v in detail["versions"]] == ["generate", "follow_up"]


def test_follow_up_on_an_unknown_session(make_client):
    response = make_client().post("/sessions/999/follow-up", json={"change": "make it faster"})
    assert response.status_code == 404


def test_follow_up_without_a_working_program(make_client):
    pipeline = make_pipeline(generator=FakeGenerator("BUGGY"), debugger=FakeDebugger(fixes=False))
    client = make_client(pipeline=pipeline)
    first = client.post("/generate", json=GENERATE).json()
    assert first["status"] == "failed" and first["session_id"] is not None
    body = client.post(
        f"/sessions/{first['session_id']}/follow-up", json={"change": "make it faster please"}
    ).json()
    assert body["status"] == "invalid"


def test_undo(make_client):
    client = make_client()
    session_id = create_session(client)
    client.post(f"/sessions/{session_id}/follow-up", json={"change": "a second change"})
    first = client.post(f"/sessions/{session_id}/undo").json()
    assert first["undone"] is True and first["current_version"] == 1
    assert first["code"] == "FIXED v1"
    second = client.post(f"/sessions/{session_id}/undo").json()
    assert second["undone"] is False and second["current_version"] == 1
    assert client.post("/sessions/999/undo").status_code == 404


# ---------------- streaming ----------------
def test_stream_sends_events_then_the_result(make_client):
    response = make_client().post("/generate?stream=true", json=GENERATE)
    assert response.headers["content-type"].startswith("application/x-ndjson")
    items = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    kinds = [item["type"] for item in items]
    assert "event" in kinds and kinds[-1] == "result"
    assert items[-1]["data"]["status"] == "passed"


# ---------------- history ----------------
def test_sessions_list_detail_and_delete(make_client):
    client = make_client()
    session_id = create_session(client)
    listing = client.get("/sessions").json()
    assert listing[0]["id"] == session_id and listing[0]["version_count"] == 1
    detail = client.get(f"/sessions/{session_id}").json()
    assert detail["versions"][0]["code"] == "FIXED v1"
    assert len(detail["versions"][0]["tests"]) == 2
    assert client.delete(f"/sessions/{session_id}").status_code == 204
    assert client.get(f"/sessions/{session_id}").status_code == 404
    assert client.delete(f"/sessions/{session_id}").status_code == 404


# ---------------- convert ----------------
CONVERT = {"code": "print(1)", "source_language": "python", "target_language": "java"}


def test_convert_creates_a_session(make_client):
    client = make_client()
    body = client.post("/convert", json=CONVERT).json()
    assert body["status"] == "verified" and body["code"] == "GOOD"
    assert body["language"] == "java" and body["source_language"] == "python"
    assert body["session_id"] is not None
    detail = client.get(f"/sessions/{body['session_id']}").json()
    assert detail["versions"][0]["kind"] == "convert"


def test_convert_into_an_existing_session(make_client):
    client = make_client()
    session_id = create_session(client)
    body = client.post("/convert", json={**CONVERT, "session_id": session_id}).json()
    assert body["session_id"] == session_id
    kinds = [v["kind"] for v in client.get(f"/sessions/{session_id}").json()["versions"]]
    assert kinds == ["generate", "convert"]


def test_convert_with_an_unknown_session(make_client):
    response = make_client().post("/convert", json={**CONVERT, "session_id": 999})
    assert response.status_code == 404


def test_convert_to_the_same_language_is_invalid(make_client):
    body = make_client().post("/convert", json={**CONVERT, "target_language": "python"}).json()
    assert body["status"] == "invalid"


# ---------------- explain, review, debug ----------------
def test_explain(make_client):
    body = make_client().post("/explain", json={"code": "print(1)", "language": "python"}).json()
    assert body["status"] == "ok"
    assert body["explanation"]["overview"] == "explained"
    assert "explained" in body["explanation"]["markdown"]


def test_explain_with_empty_code_is_invalid(make_client):
    body = make_client().post("/explain", json={"code": "  ", "language": "python"}).json()
    assert body["status"] == "invalid"


def test_review(make_client):
    body = make_client().post("/review", json={"code": "print(1)", "language": "python"}).json()
    assert body["status"] == "ok"
    assert body["review"]["summary"] == "looks fine"


def test_debug_fixes_and_stores_the_result(make_client):
    client = make_client()
    body = client.post("/debug", json={"code": "BAD", "language": "python"}).json()
    assert body["status"] == "fixed" and body["code"] == "GOOD"
    assert body["session_id"] is not None
    detail = client.get(f"/sessions/{body['session_id']}").json()
    assert detail["versions"][0]["kind"] == "debug"


def test_debug_without_a_problem_stores_nothing(make_client):
    client = make_client()
    body = client.post("/debug", json={"code": "GOOD", "language": "python"}).json()
    assert body["status"] == "no_problem"
    assert body["session_id"] is None
    assert client.get("/sessions").json() == []
    


def test_home_redirects_to_the_docs(make_client):
    response = make_client().get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/docs"