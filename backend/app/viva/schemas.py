from typing import Literal

from pydantic import BaseModel, Field

ProbeType = Literal["commit_anomaly", "blast_radius", "tradeoff", "implementation", "followup"]
CategoryType = Literal["architecture", "implementation", "edge_cases", "tradeoffs"]
VerdictType = Literal["correct", "partial", "wrong"]


class GeneratedQuestionLLM(BaseModel):
    probe_type: ProbeType = "implementation"
    category: CategoryType = "implementation"
    question_text: str = Field(..., min_length=10)
    expected_points: list[str] = Field(default_factory=list)


class IdealSolutionSchema(BaseModel):
    summary: str
    key_points_to_hit: list[str] = Field(default_factory=list)
    code_reference: str


class TurnEvaluationLLM(BaseModel):
    verdict: VerdictType
    turn_score: int = Field(..., ge=0, le=100)
    detected_vagueness: bool = False
    matched_points: list[str] = Field(default_factory=list)
    why_it_was_wrong: list[str] = Field(default_factory=list)
    ideal_solution: IdealSolutionSchema
    follow_up_needed: bool = False
    follow_up_question: str | None = None
