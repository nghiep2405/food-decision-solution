from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.core.errors import AppError
from app.data.contracts import SearchContext, SearchMode
from app.features.feedback_refinement.schemas import ChangeSummary, RankChange


def apply_context_patch(
    parent: SearchContext,
    patch: dict[str, Any],
    *,
    feedback_type: str,
) -> SearchContext:
    """Return a validated context; never invent radius, budget, dish or flavor values."""

    payload = parent.model_dump(mode="json", by_alias=True)
    _deep_merge(payload, patch)

    if feedback_type == "want_vegetarian":
        if parent.mode == SearchMode.DIRECT:
            payload["query"] = "món chay"
        else:
            if not parent.consent.preferences:
                raise AppError(
                    "Cần cho phép sử dụng sở thích trước khi áp dụng yêu cầu món chay.",
                    status_code=422,
                    code="preference_consent_required",
                )
            preferences = payload.get("preferences") or {}
            cuisines = list(preferences.get("cuisines") or [])
            if "vegetarian" not in cuisines:
                cuisines.append("vegetarian")
            preferences.update({"cuisines": cuisines, "isColdStart": False})
            payload["preferences"] = preferences

    if feedback_type == "change_dish" and not patch.get("query"):
        raise AppError(
            "Hãy nhập món ăn mới trước khi refinement.",
            status_code=422,
            code="missing_refinement_value",
        )
    if feedback_type == "change_flavor":
        flavors = ((patch.get("preferences") or {}).get("flavors") or [])
        if not flavors:
            raise AppError(
                "Hãy nhập khẩu vị mới trước khi refinement.",
                status_code=422,
                code="missing_refinement_value",
            )
        if not parent.consent.preferences:
            raise AppError(
                "Cần cho phép sử dụng sở thích trước khi đổi khẩu vị.",
                status_code=422,
                code="preference_consent_required",
            )

    return SearchContext.model_validate(payload)


def build_change_summary(previous_items: list[dict], next_items: list[Any]) -> ChangeSummary:
    previous_ranks = {
        item["restaurant"]["id"]: item.get("rank") for item in previous_items
    }
    next_ranks = {item.restaurant.id: item.rank for item in next_items}
    previous_ids = list(previous_ranks)
    next_ids = list(next_ranks)
    changes = [
        RankChange(
            restaurant_id=restaurant_id,
            previous_rank=previous_ranks.get(restaurant_id),
            new_rank=next_ranks.get(restaurant_id),
        )
        for restaurant_id in sorted(set(previous_ids) | set(next_ids))
        if previous_ranks.get(restaurant_id) != next_ranks.get(restaurant_id)
    ]
    return ChangeSummary(
        previous_top_restaurant_id=previous_ids[0] if previous_ids else None,
        new_top_restaurant_id=next_ids[0] if next_ids else None,
        added_restaurant_ids=[item for item in next_ids if item not in previous_ranks],
        removed_restaurant_ids=[item for item in previous_ids if item not in next_ranks],
        rank_changes=changes,
    )


def _deep_merge(target: dict[str, Any], patch: dict[str, Any]) -> None:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = deepcopy(value)
