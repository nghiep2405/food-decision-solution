from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.data.contracts import (
    ApiModel,
    BudgetInput,
    RankedRestaurant,
    SearchArea,
)


FeedbackKind = Literal["session_refinement", "data_correction"]
SessionFeedbackType = Literal[
    "too_far",
    "too_expensive",
    "exclude_restaurant",
    "want_vegetarian",
    "change_dish",
    "change_flavor",
]
CorrectionFeedbackType = Literal[
    "incorrect_menu",
    "incorrect_price",
    "incorrect_location",
    "incorrect_restaurant_info",
    "inappropriate_review_warning",
]
FeedbackType = SessionFeedbackType | CorrectionFeedbackType


class PreferencesPatch(ApiModel):
    cuisines: list[str] | None = None
    flavors: list[str] | None = None
    occasion: str | None = None


class FiltersPatch(ApiModel):
    min_rating: float | None = Field(default=None, ge=0, le=5)
    open_now: bool | None = None
    sort_by: str | None = Field(
        default=None,
        pattern="^(recommended|distance|rating|price)$",
    )


class SearchContextPatch(ApiModel):
    query: str | None = Field(default=None, max_length=100)
    preferences: PreferencesPatch | None = None
    search_area: SearchArea | None = None
    budget: BudgetInput | None = None
    diner_count: int | None = Field(default=None, ge=1, le=50)
    filters: FiltersPatch | None = None


class FeedbackInput(ApiModel):
    kind: FeedbackKind
    actor_type: Literal["user", "restaurant_owner"] = "user"
    actor_id: str | None = Field(default=None, max_length=100)
    target_type: Literal[
        "restaurant",
        "menu_item",
        "price",
        "location",
        "result_relevance",
        "review_warning",
    ]
    target_id: str = Field(min_length=1, max_length=200)
    feedback_type: FeedbackType
    description: str | None = Field(default=None, max_length=1000)
    evidence_path: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_kind_and_type(self) -> "FeedbackInput":
        session_types = {
            "too_far", "too_expensive", "exclude_restaurant",
            "want_vegetarian", "change_dish", "change_flavor",
        }
        if (self.feedback_type in session_types) != (self.kind == "session_refinement"):
            raise ValueError("feedbackType does not match feedback kind")
        return self


class FeedbackCreateRequest(ApiModel):
    decision_run_id: str | None = None
    feedback: FeedbackInput


class FeedbackReceipt(ApiModel):
    id: str
    decision_run_id: str | None = None
    kind: FeedbackKind
    status: Literal["pending", "accepted", "rejected", "merged"]
    message: str
    submitted_at: datetime
    applied_decision_run_id: str | None = None


class RefinementRequest(ApiModel):
    parent_decision_run_id: str = Field(min_length=1)
    feedback: FeedbackInput
    context_patch: SearchContextPatch = Field(default_factory=SearchContextPatch)
    excluded_restaurant_ids: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def require_session_feedback(self) -> "RefinementRequest":
        if self.feedback.kind != "session_refinement":
            raise ValueError("Refinement requires session_refinement feedback")
        return self


class RankChange(ApiModel):
    restaurant_id: str
    previous_rank: int | None = None
    new_rank: int | None = None


class ChangeSummary(ApiModel):
    previous_top_restaurant_id: str | None = None
    new_top_restaurant_id: str | None = None
    added_restaurant_ids: list[str] = Field(default_factory=list)
    removed_restaurant_ids: list[str] = Field(default_factory=list)
    rank_changes: list[RankChange] = Field(default_factory=list)


class RefinedRankedResult(ApiModel):
    decision_run_id: str
    parent_decision_run_id: str
    iteration: int = Field(ge=2)
    applied_feedback: list[str]
    excluded_restaurant_ids: list[str]
    search_context: dict
    items: list[RankedRestaurant]
    change_summary: ChangeSummary
    feedback_receipt: FeedbackReceipt
