import json
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Current UTC time without a timezone (SQLite does not store timezones)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class ChatSession(Base):
    """One conversation about one program."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    language: Mapped[str] = mapped_column(String(20))
    base_request: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    versions: Mapped[list["CodeVersion"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="CodeVersion.id",
    )


class CodeVersion(Base):
    """One run that produced code (generate, follow_up, convert or debug)."""

    __tablename__ = "code_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    request: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(20))
    source_language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    input_code: Mapped[str | None] = mapped_column(Text, nullable=True)  # pasted or original code
    code: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(Text, default="")
    explanation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    events_json: Mapped[str] = mapped_column(Text, default="[]")
    debug_attempts: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # False after "undo"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    session: Mapped[ChatSession] = relationship(back_populates="versions")
    test_results: Mapped[list["CaseResult"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="CaseResult.id",
    )

    @property
    def explanation_data(self) -> dict | None:
        return json.loads(self.explanation_json) if self.explanation_json else None

    @property
    def review_data(self) -> dict | None:
        return json.loads(self.review_json) if self.review_json else None

    @property
    def events(self) -> list[str]:
        return json.loads(self.events_json or "[]")


class CaseResult(Base):
    """The result of one test case for one code version."""

    __tablename__ = "test_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("code_versions.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    input_text: Mapped[str] = mapped_column(Text, default="")
    expected_output: Mapped[str] = mapped_column(Text, default="")
    actual_output: Mapped[str] = mapped_column(Text, default="")
    stderr: Mapped[str] = mapped_column(Text, default="")
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timed_out: Mapped[bool] = mapped_column(Boolean, default=False)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String(50), nullable=True)

    version: Mapped[CodeVersion] = relationship(back_populates="test_results")