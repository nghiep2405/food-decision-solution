"""Versioned ranking weight configurations and validation for FINAL-05."""

from __future__ import annotations

import os
from typing import Literal

from pydantic import Field, model_validator

from app.data.contracts import ApiModel, SearchMode


ScoringMode = Literal["deterministic", "agent_only", "hybrid"]


class WeightProfile(ApiModel):
    """Validated weight configuration for ranking signals (sum of weights == 1.0)."""

    weight_version: str = Field(min_length=1)
    description: str = ""
    target_mode: Literal["any", "direct", "recommendation"] = "any"
    relevance: float = Field(ge=0.0, le=1.0)
    distance: float = Field(ge=0.0, le=1.0)
    rating: float = Field(ge=0.0, le=1.0)
    price_fit: float = Field(ge=0.0, le=1.0)
    menu_confidence: float = Field(ge=0.0, le=1.0)
    review_reliability: float = Field(ge=0.0, le=1.0)
    agent_blend_alpha: float = Field(default=0.35, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_weight_sum(self) -> "WeightProfile":
        total = (
            self.relevance
            + self.distance
            + self.rating
            + self.price_fit
            + self.menu_confidence
            + self.review_reliability
        )
        if abs(total - 1.0) > 1e-4:
            raise ValueError(
                f"WeightProfile '{self.weight_version}' weights must sum to 1.0, got {total:.6f}"
            )
        return self

    def signal_weights_for_mode(self, mode: SearchMode) -> dict[str, float]:
        relevance_key = "dishRelevance" if mode == SearchMode.DIRECT else "preferenceMatch"
        return {
            relevance_key: self.relevance,
            "distance": self.distance,
            "rating": self.rating,
            "priceFit": self.price_fit,
            "menuConfidence": self.menu_confidence,
            "reviewReliability": self.review_reliability,
        }


WEIGHT_PROFILES: dict[str, WeightProfile] = {
    "equal_v1": WeightProfile(
        weight_version="equal_v1",
        description="Uniform 1/6 weights across all six ranking signals.",
        target_mode="any",
        relevance=round(1.0 / 6.0, 6),
        distance=round(1.0 / 6.0, 6),
        rating=round(1.0 / 6.0, 6),
        price_fit=round(1.0 / 6.0, 6),
        menu_confidence=round(1.0 / 6.0, 6),
        review_reliability=round(1.0 - 5 * round(1.0 / 6.0, 6), 6),
        agent_blend_alpha=0.0,
    ),
    "mvp_handcrafted_v1": WeightProfile(
        weight_version="mvp_handcrafted_v1",
        description="Original MVP handcrafted shared weight profile.",
        target_mode="any",
        relevance=0.28,
        distance=0.22,
        rating=0.18,
        price_fit=0.16,
        menu_confidence=0.08,
        review_reliability=0.08,
        agent_blend_alpha=0.40,
    ),
    "direct_v1": WeightProfile(
        weight_version="direct_v1",
        description="Dev-tuned profile for Direct Search prioritizing dish evidence quality, price fit, menu verification, and review reliability.",
        target_mode="direct",
        relevance=0.24,
        distance=0.14,
        rating=0.12,
        price_fit=0.20,
        menu_confidence=0.10,
        review_reliability=0.20,
        agent_blend_alpha=0.25,
    ),
    "recommendation_v1": WeightProfile(
        weight_version="recommendation_v1",
        description="Dev-tuned profile for Personalized Recommendation prioritizing preference/context match, distance, price fit, and review reliability.",
        target_mode="recommendation",
        relevance=0.38,
        distance=0.14,
        rating=0.12,
        price_fit=0.14,
        menu_confidence=0.10,
        review_reliability=0.12,
        agent_blend_alpha=0.25,
    ),
}

DEFAULT_WEIGHT_STRATEGY = "mode_adaptive_v1"


def resolve_weight_profile(
    weight_version: str | None,
    mode: SearchMode,
) -> WeightProfile:
    """Resolve an explicit WeightProfile or mode-adaptive profile (`direct_v1` vs `recommendation_v1`)."""

    requested = (
        weight_version
        or os.getenv("RECOMMENDATION_WEIGHT_VERSION")
        or DEFAULT_WEIGHT_STRATEGY
    ).strip()

    if requested == "mode_adaptive_v1":
        target_key = "direct_v1" if mode == SearchMode.DIRECT else "recommendation_v1"
        return WEIGHT_PROFILES[target_key]

    if requested in WEIGHT_PROFILES:
        return WEIGHT_PROFILES[requested]

    raise ValueError(
        f"Unknown weight_version '{requested}'. Allowed: {sorted([*WEIGHT_PROFILES.keys(), 'mode_adaptive_v1'])}"
    )


__all__ = [
    "DEFAULT_WEIGHT_STRATEGY",
    "ScoringMode",
    "WEIGHT_PROFILES",
    "WeightProfile",
    "resolve_weight_profile",
]
