"""Follow-up edits in plain English, with version history and undo."""

from collections.abc import Callable
from dataclasses import dataclass

from src.workflow.graph import Pipeline, get_pipeline
from src.workflow.state import STATUS_INVALID, STATUS_PASSED, STATUS_UNVERIFIED, WorkflowState
from src.utils.validators import check_harmful, clean_text

MIN_CHANGE_CHARS = 5
MAX_CHANGE_CHARS = 2000
# A version is saved only when it passed its tests (or could not be verified).
SAVED_STATUSES = {STATUS_PASSED, STATUS_UNVERIFIED}


@dataclass
class Version:
    number: int
    code: str
    status: str
    message: str
    change: str | None = None  # None for the first version


def build_follow_up_request(base_request: str, changes: list[str]) -> str:
    """The text the Requirement Analyzer sees: the original task plus every change so far."""
    numbered = "\n".join(f"{i}. {c.strip()}" for i, c in enumerate(changes, 1))
    return (
        f"{base_request.strip()}\n\n"
        "The program has already been written and is now being modified. "
        "Apply ALL of these changes, in order. A later change takes priority over earlier "
        "behaviour wherever they conflict, and a change that says \"instead\" replaces the "
        "old output in every case, including inputs that also match the old rules:\n"
        f"{numbered}\n"
        "Describe the task as the final, updated program: its original behaviour plus every "
        "change. State exactly which rule wins when two rules could apply to the same input."
    )


def _rejected(message: str) -> WorkflowState:
    return {"status": STATUS_INVALID, "message": message, "events": [message]}


class CodingSession:
    """One conversation about one program: the request, the changes and the versions."""

    def __init__(self, pipeline: Pipeline | None = None) -> None:
        self.pipeline = pipeline or get_pipeline()
        self.base_request = ""
        self.language = ""
        self.versions: list[Version] = []

    @property
    def current(self) -> Version | None:
        return self.versions[-1] if self.versions else None

    @property
    def changes(self) -> list[str]:
        return [v.change for v in self.versions if v.change]
    
    def restore(self, base_request: str, language: str, versions: list[Version]) -> None:
        """Load a saved conversation (for example from the database)."""
        self.base_request = base_request
        self.language = language
        self.versions = list(versions)

    def start(
        self,
        request: str,
        language: str,
        on_event: Callable[[str], None] | None = None,
    ) -> WorkflowState:
        """Begin a new program (this forgets any earlier versions)."""
        self.versions = []
        self.base_request = request
        self.language = language
        state = self._run(request, language, None, None, on_event)
        self._save(state, change=None)
        return state

    def follow_up(
        self,
        change_request: str,
        on_event: Callable[[str], None] | None = None,
    ) -> WorkflowState:
        """Change the current program using a plain-English instruction."""
        change = clean_text(change_request)
        if self.current is None:
            return _rejected(
                "There is no working program yet. Describe the program you want first."
            )
        if len(change) < MIN_CHANGE_CHARS:
            return _rejected("Please describe the change you want in a few words.")
        if len(change) > MAX_CHANGE_CHARS:
            return _rejected(f"The change description is too long (limit {MAX_CHANGE_CHARS} characters).")
        harmful = check_harmful(change)
        if not harmful.ok:
            return _rejected(harmful.message)

        request = build_follow_up_request(self.base_request, self.changes + [change])
        state = self._run(request, self.language, self.current.code, change, on_event)
        self._save(state, change)
        return state

    def undo(self) -> Version | None:
        """Drop the latest version and return the one that is now current."""
        if len(self.versions) > 1:
            self.versions.pop()
        return self.current

    # ------------------------------------------------------------------
    def _run(self, request, language, previous_code, change, on_event) -> WorkflowState:
        final: WorkflowState = {}
        for _node, update, final in self.pipeline.stream(
            request, language, previous_code=previous_code, change_request=change
        ):
            if on_event:
                for event in update.get("events", []):
                    on_event(event)
        return final

    def _save(self, state: WorkflowState, change: str | None) -> None:
        code = state.get("code")
        if code and state.get("status") in SAVED_STATUSES:
            self.versions.append(
                Version(
                    number=len(self.versions) + 1,
                    code=code,
                    status=state["status"],
                    message=state.get("message", ""),
                    change=change,
                )
            )