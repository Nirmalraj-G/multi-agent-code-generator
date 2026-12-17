from pathlib import Path

from tests.test_workflow import make_pipeline

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_DOCUMENTS = [
    "README.md",
    "docs/requirements.md",
    "docs/architecture.md",
    "docs/test_scenarios.md",
    "docs/workflow_diagram.md",
    "docs/report/report_outline.md",
]


def test_required_documents_exist_and_are_not_empty():
    for name in REQUIRED_DOCUMENTS:
        path = ROOT / name
        assert path.exists(), f"{name} is missing"
        assert len(path.read_text(encoding="utf-8").strip()) > 300, f"{name} looks empty"


def test_workflow_diagram_shows_every_node_of_the_graph():
    diagram = (ROOT / "docs" / "workflow_diagram.md").read_text(encoding="utf-8")
    nodes = make_pipeline().graph.get_graph().nodes
    missing = [node for node in nodes if not node.startswith("__") and node not in diagram]
    assert not missing, f"run scripts/export_diagram.py again: {missing}"


def test_readme_explains_how_to_set_up_and_run_everything():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for command in [
        "uv sync",
        "docker build",
        "ollama pull",
        "uvicorn src.api.main:app",
        "streamlit run ui/app.py",
    ]:
        assert command in text, f"the README does not mention: {command}"