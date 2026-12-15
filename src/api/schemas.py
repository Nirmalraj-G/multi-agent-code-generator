from datetime import datetime

from pydantic import BaseModel, Field

MAX_TEXT = 20_000
MAX_CODE = 100_000


# ------------------------------ requests ------------------------------
class GenerateRequest(BaseModel):
    request: str = Field(min_length=1, max_length=MAX_TEXT, description="What the program should do")
    language: str = Field(default="python", description="python, javascript, java, c or cpp")


class FollowUpRequest(BaseModel):
    change: str = Field(min_length=1, max_length=MAX_TEXT, description="The change, in plain English")


class ConvertRequest(BaseModel):
    code: str = Field(max_length=MAX_CODE)
    source_language: str
    target_language: str
    session_id: int | None = Field(default=None, description="Store the result in this session")


class ExplainRequest(BaseModel):
    """Also used for /review."""

    code: str = Field(max_length=MAX_CODE)
    language: str = "python"
    description: str = Field(default="", max_length=MAX_TEXT)


class DebugRequest(BaseModel):
    code: str = Field(max_length=MAX_CODE)
    language: str = "python"
    problem: str = Field(default="", max_length=MAX_TEXT)
    sample_input: str = Field(default="", max_length=MAX_TEXT)
    expected_output: str = Field(default="", max_length=MAX_TEXT)
    session_id: int | None = None


# ------------------------------ responses ------------------------------
class CaseOut(BaseModel):
    name: str
    description: str = ""
    input: str = ""
    expected_output: str = ""
    actual_output: str = ""
    stderr: str = ""
    passed: bool
    timed_out: bool = False


class IssueOut(BaseModel):
    severity: str
    category: str = ""
    description: str
    suggestion: str = ""


class ReviewOut(BaseModel):
    summary: str = ""
    issues: list[IssueOut] = Field(default_factory=list)
    needs_revision: bool = False


class ExplanationOut(BaseModel):
    overview: str = ""
    steps: list[str] = Field(default_factory=list)
    time_complexity: str = "unknown"
    space_complexity: str = "unknown"
    complexity_reasoning: str = ""
    optimization_suggestions: list[str] = Field(default_factory=list)
    markdown: str = ""


class RunResponse(BaseModel):
    """The result of generate, follow-up, convert and debug."""

    kind: str
    status: str
    message: str = ""
    session_id: int | None = None
    version_id: int | None = None
    language: str = ""
    source_language: str | None = None
    code: str = ""
    events: list[str] = Field(default_factory=list)
    debug_attempts: int = 0
    tests: list[CaseOut] = Field(default_factory=list)
    review: ReviewOut | None = None
    explanation: ExplanationOut | None = None


class ExplainResponse(BaseModel):
    status: str
    message: str = ""
    explanation: ExplanationOut | None = None


class ReviewResponse(BaseModel):
    status: str
    message: str = ""
    review: ReviewOut | None = None


class UndoResponse(BaseModel):
    session_id: int
    undone: bool
    current_version: int | None = None
    code: str = ""


class VersionOut(BaseModel):
    id: int
    number: int
    kind: str
    request: str = ""
    language: str
    source_language: str | None = None
    status: str
    message: str = ""
    code: str = ""
    events: list[str] = Field(default_factory=list)
    debug_attempts: int = 0
    is_active: bool = True
    created_at: datetime
    tests: list[CaseOut] = Field(default_factory=list)
    review: ReviewOut | None = None
    explanation: ExplanationOut | None = None


class SessionSummary(BaseModel):
    id: int
    title: str
    language: str
    created_at: datetime
    updated_at: datetime
    version_count: int


class SessionDetail(BaseModel):
    id: int
    title: str
    language: str
    base_request: str = ""
    created_at: datetime
    updated_at: datetime
    versions: list[VersionOut] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str  # "ok" or "degraded"
    llm_model: str
    llm_ok: bool
    llm_message: str = ""
    sandbox_ok: bool
    sandbox_message: str = ""