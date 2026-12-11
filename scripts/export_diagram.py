from pathlib import Path

from src.workflow.graph import get_pipeline

mermaid = get_pipeline().graph.get_graph().draw_mermaid()

out = Path("docs/workflow_diagram.md")
out.write_text("# Agent workflow\n\n```mermaid\n" + mermaid + "\n```\n", encoding="utf-8")
print(mermaid)
print(f"\nSaved to {out}")