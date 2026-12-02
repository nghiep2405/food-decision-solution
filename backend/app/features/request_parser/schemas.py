"""Pydantic schemas for FINAL-01 Conversational Request Parser."""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field, field_validator

from app.data.contracts import (
    ApiModel,
    BudgetMode,
    ParsedRequestDraft,
    SearchContextDraft,
    SearchMode,
    to_camel,
)


class ParseRequestInput(ApiModel):
    """Input payload for POST /api/v1/requests/parse."""

    text: str = Field(min_length=1, max_length=600)
    entry_mode_hint: SearchMode | None = None

    @field_validator("text", mode="before")
    @classmethod
    def normalize_input_text(cls, value: Any) -> str:
        if isinstance(value, str):
            collapsed = " ".join(value.strip().split())
            if not collapsed:
                raise ValueError("Nội dung yêu cầu không được để trống.")
            return collapsed
        return value


class AgentRawParseOutput(ApiModel):
    """Permitted fields returned by an LLM request-parser before guardrail sanitization."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )

    mode: str | None = None
    query: str | None = None
    cuisines: list[str] = Field(default_factory=list)
    flavors: list[str] = Field(default_factory=list)
    occasion: str | None = None
    time: str | None = None
    area_preference: str | None = None
    radius_km: float | None = None
    budget_amount: int | None = None
    budget_mode: BudgetMode | None = None
    diner_count: int | None = None
    min_rating: float | None = None
    open_now: bool | None = None
    is_cold_start_candidate: bool = False
    negated_terms: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    confidence: float | None = None


__all__ = [
    "AgentRawParseOutput",
    "ParseRequestInput",
    "ParsedRequestDraft",
    "SearchContextDraft",
]
