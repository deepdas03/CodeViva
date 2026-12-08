from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    repo_url: str = Field(..., examples=["https://github.com/tiangolo/fastapi"])


class ProjectCreatedResponse(BaseModel):
    id: str
    repo_url: str
    repo_name: str
    status: str
    worker_mode: str


class ProjectDetailResponse(BaseModel):
    id: str
    repo_url: str
    repo_name: str
    commit_sha: str | None
    status: str
    status_message: str | None
    symbol_count: int
    git_metrics: dict[str, Any] | None
    graph_summary: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class CodeSymbolResponse(BaseModel):
    id: str
    file_path: str
    language: str
    symbol_name: str
    qualified_name: str
    symbol_type: str
    start_line: int
    end_line: int
    parameters: list[str]
    docstring: str | None
    complexity: int
    callers: list[str]
    callees: list[str]
    centrality_score: float
    hotspot_score: float
    source_code: str


class HotspotsResponse(BaseModel):
    project_id: str
    repo_name: str
    stt_glossary: list[str]
    bulk_drop_commits: list[dict[str, Any]]
    hotspots: list[CodeSymbolResponse]


class VivaSessionCreateRequest(BaseModel):
    project_id: str
    mode: str = Field(default="voice", pattern="^(voice|text)$")
    difficulty: str = Field(default="strict", pattern="^(practice|strict)$")
    num_questions: int = Field(default=5, ge=1, le=10)
    candidate_name: str | None = Field(default=None, max_length=120)


class VivaTurnPayload(BaseModel):
    id: str
    turn_index: int
    parent_turn_id: str | None
    probe_type: str
    category: str
    question_text: str
    question_audio_path: str | None
    file_path: str | None
    symbol_name: str | None
    line_range: list[int] | None
    source_code: str | None
    call_graph_context: dict[str, list[str]] | None = None


class VivaSessionCreatedResponse(BaseModel):
    session_id: str
    project_id: str
    mode: str
    difficulty: str
    state: str
    pass_threshold: float
    total_questions: int
    stt_glossary: list[str]
    current_turn: VivaTurnPayload


class VivaSessionDetailResponse(BaseModel):
    session_id: str
    project_id: str
    repo_name: str
    mode: str
    difficulty: str
    state: str
    pass_threshold: float
    total_questions: int
    correctness_percentage: float | None
    passed: bool | None
    stt_glossary: list[str]
    current_turn: VivaTurnPayload | None


class AnswerSubmitRequest(BaseModel):
    answer_transcript: str = Field(..., min_length=1)
    think_latency_ms: int | None = Field(default=None, ge=0)
    speech_duration_ms: int | None = Field(default=None, ge=0)


class AnswerSubmitResponse(BaseModel):
    completed: bool
    transcript: str
    evaluation: dict[str, Any]
    next_turn: VivaTurnPayload | None
    report_url: str | None = None


class RetryTurnResponse(BaseModel):
    turn_id: str
    evaluation: dict[str, Any]
    correctness_percentage: float | None
    passed: bool | None

