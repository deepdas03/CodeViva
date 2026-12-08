import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class EmbeddingType(TypeDecorator):
    """Stores embeddings as pgvector Vector(768) in Postgres and JSON in SQLite."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(768))
        return dialect.type_descriptor(JSON())


class Base(DeclarativeBase):
    """Declarative base for CodeViva ORM models."""


class Project(Base):
    """Ingested GitHub repository and its structural git/graph metadata."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    repo_url: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    repo_name: Mapped[str] = mapped_column(String(255), nullable=False)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    git_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    graph_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    symbols: Mapped[list["CodeSymbol"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    viva_sessions: Mapped[list["VivaSession"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )


class CodeSymbol(Base):
    """Extracted AST symbol (function, method, or class) with call-graph metrics."""

    __tablename__ = "code_symbols"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    qualified_name: Mapped[str] = mapped_column(String(500), nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(32), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    parameters: Mapped[list[str]] = mapped_column(JSON, default=list)
    docstring: Mapped[str | None] = mapped_column(Text, nullable=True)
    complexity: Mapped[int] = mapped_column(Integer, default=1)
    callers: Mapped[list[str]] = mapped_column(JSON, default=list)
    callees: Mapped[list[str]] = mapped_column(JSON, default=list)
    centrality_score: Mapped[float] = mapped_column(Float, default=0.0)
    hotspot_score: Mapped[float] = mapped_column(Float, default=0.0)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    project: Mapped["Project"] = relationship(back_populates="symbols")


class VivaSession(Base):
    """Oral-defense session state, pass threshold, and final rubric scores."""

    __tablename__ = "viva_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="voice")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="strict")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="questioning")
    pass_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=70.0)
    correctness_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    stt_glossary: Mapped[list[str]] = mapped_column(JSON, default=list)
    rubric_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    project: Mapped["Project"] = relationship(back_populates="viva_sessions")
    turns: Mapped[list["VivaTurn"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="VivaTurn.turn_index",
    )


class VivaTurn(Base):
    """Individual viva question, candidate voice/text response, and diagnostic evaluation."""

    __tablename__ = "viva_turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("viva_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_turn_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("viva_turns.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_symbol_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("code_symbols.id", ondelete="SET NULL"),
        nullable=True,
    )
    probe_type: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="implementation")
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_audio_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    expected_points: Mapped[list[str]] = mapped_column(JSON, default=list)
    answer_transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_audio_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    think_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    speech_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stt_avg_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped["VivaSession"] = relationship(back_populates="turns")
    target_symbol: Mapped["CodeSymbol | None"] = relationship()
