"""Prompt templates and mode-aware ranking policy for FINAL-05 Recommendation Agent."""

from __future__ import annotations

import json
from typing import Any

from app.data.contracts import Preferences, RestaurantCandidate, SearchContext, SearchMode


PROMPT_VERSION = "final05-rec-v2"
DEFAULT_MODEL_VERSION = "faculty-llm-v1"
FALLBACK_MODEL_VERSION = "deterministic-fallback-v2"

DIRECT_MODE_POLICY = (
    "CHÍNH SÁCH CHẾ ĐỘ DIRECT SEARCH (`mode = 'direct'`): "
    "Danh sách ứng viên ĐÃ QUA bộ lọc cứng về món ăn bắt buộc (`query`). "
    "KHÔNG lặp lại việc loại quán theo món; hãy đánh giá dựa trên độ khớp/độ xác minh của món ăn (`dishRelevance`), "
    "khoảng cách (`distance`), độ phù hợp ngân sách (`priceFit`), thực đơn xác minh (`menuConfidence`), `rating` và `reviewReliability`."
)

RECOMMENDATION_MODE_POLICY = (
    "CHÍNH SÁCH CHẾ ĐỘ PERSONALIZED RECOMMENDATION (`mode = 'recommendation'`): "
    "Ưu tiên mức độ phù hợp với sở thích và bối cảnh người dùng (`preferenceMatch`: nhóm món, khẩu vị, hoàn cảnh, thời điểm và từ khóa mềm nếu có). "
    "Nếu `isColdStart = true` và người dùng không cung cấp sở thích, tuyệt đối KHÔNG tự bịa sở thích mà xếp hạng dựa trên khoảng cách, giá, điểm đánh giá và độ tin cậy review."
)

SYSTEM_PROMPT = """Bạn là Recommendation & Ranking Agent cho hệ thống Food Decision System.
Nhiệm vụ của bạn là xếp hạng danh sách ứng viên quán ăn ĐÃ ĐƯỢC LỌC CỨNG (pre-filtered candidates) theo đúng chính sách của `mode` và giải thích ngắn gọn bằng tiếng Việt.

QUY TẮC BẮT BUỘC (GUARDRAILS):
1. CHỈ ĐƯỢC chọn và xếp hạng các `restaurantId` nằm trong `allowedCandidateIds`. Tuyệt đối KHÔNG tự bịa thêm quán ăn hoặc đưa quán ngoài danh sách vào kết quả.
2. KHÔNG tự suy đoán hoặc bịa đặt món ăn, giá tiền, điểm đánh giá, khoảng cách, sở thích hay giờ mở cửa nếu dữ liệu ứng viên đang là `null` hoặc `unknown`.
3. Tuân thủ nghiêm ngặt `modePolicy` trong user prompt:
   - Với `mode = "direct"`: dùng tín hiệu `dishRelevance` (chất lượng bằng chứng món ăn), không tính đúp điều kiện nhị phân đã lọc.
   - Với `mode = "recommendation"`: dùng tín hiệu `preferenceMatch` theo sở thích/ngữ cảnh được cấp phép; nếu Cold-start không có sở thích thì đưa `preferenceMatch` vào `missingSignals`.
4. Nếu bất kỳ tín hiệu nào bị thiếu (`dishRelevance`/`preferenceMatch`, `distance`, `rating`, `priceFit`, `menuConfidence`, `reviewReliability`), phải liệt kê vào `missingSignals` và KHÔNG coi tín hiệu thiếu là điểm 0.
5. Giải thích (`reasons`) phải bám sát dữ liệu thực tế của từng ứng viên và nêu rõ cảnh báo nếu menu/giá chưa xác minh hoặc đã cũ.
6. Trả về DUY NHẤT một JSON object hợp lệ theo cấu trúc:
{
  "rankings": [
    {
      "restaurantId": "<id trong allowedCandidateIds>",
      "score": <số thực từ 0 đến 100>,
      "reasons": ["<lý do ngắn gọn bằng tiếng Việt>"],
      "usedSignals": ["<danh sách tín hiệu thực sự có dữ liệu>"],
      "missingSignals": ["<tín hiệu bị thiếu nếu có>"]
    }
  ]
}"""


def serialize_candidate_for_prompt(
    candidate: RestaurantCandidate,
    *,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Serialize only factual, verified/explicitly-labeled fields of a candidate for the LLM prompt."""

    dishes_payload = []
    for dish in candidate.matching_dishes:
        dishes_payload.append(
            {
                "menuItemId": dish.menu_item_id,
                "name": dish.name,
                "priceMin": dish.price_min,
                "priceMax": dish.price_max,
                "verificationStatus": dish.verification_status.value,
            }
        )

    return {
        "restaurantId": candidate.id,
        "name": candidate.name,
        "distanceKm": candidate.distance_km,
        "rating": candidate.rating,
        "reviewCount": candidate.review_count,
        "openingStatus": candidate.opening_status.value,
        "estimatedPricePerPerson": candidate.estimated_price_per_person,
        "verificationStatus": candidate.verification_status.value,
        "matchingDishes": dishes_payload,
        "tags": tags or [],
        "reviewSummary": (
            {
                "status": candidate.review_summary.status,
                "riskLevel": candidate.review_summary.risk_level,
                "confidence": candidate.review_summary.confidence,
                "evidenceStatus": candidate.review_summary.evidence_status.value,
                "reasons": list(candidate.review_summary.reasons),
            }
            if candidate.review_summary is not None
            else None
        ),
        "warnings": list(candidate.warnings),
    }


def build_agent_user_prompt(
    search_context: SearchContext,
    candidates: list[RestaurantCandidate],
    *,
    tags_by_restaurant_id: dict[str, list[str]] | None = None,
    weight_version: str | None = None,
) -> str:
    """Build the structured JSON user prompt with explicit modePolicy for the Recommendation Agent."""

    tags_lookup = tags_by_restaurant_id or {}
    prefs = search_context.preferences or Preferences()
    budget = search_context.budget
    mode_policy = (
        DIRECT_MODE_POLICY
        if search_context.mode == SearchMode.DIRECT
        else RECOMMENDATION_MODE_POLICY
    )

    payload = {
        "promptVersion": PROMPT_VERSION,
        "weightVersion": weight_version,
        "modePolicy": mode_policy,
        "allowedCandidateIds": [candidate.id for candidate in candidates],
        "searchContext": {
            "mode": search_context.mode.value,
            "query": search_context.query,
            "preferences": {
                "cuisines": prefs.cuisines if search_context.consent.preferences else [],
                "flavors": prefs.flavors if search_context.consent.preferences else [],
                "occasion": prefs.occasion,
                "historyItems": (
                    prefs.history_items or []
                    if search_context.consent.eating_history
                    else []
                ),
                "isColdStart": prefs.is_cold_start,
            },
            "budget": (
                {
                    "mode": budget.mode.value,
                    "amount": budget.amount,
                    "perPersonBudget": budget.per_person_budget,
                    "totalBudget": budget.total_budget,
                }
                if budget is not None
                else None
            ),
            "dinerCount": search_context.diner_count,
            "time": search_context.time,
            "filters": {
                "minRating": search_context.filters.min_rating,
                "openNow": search_context.filters.open_now,
                "sortBy": search_context.filters.sort_by,
            },
        },
        "candidates": [
            serialize_candidate_for_prompt(
                candidate,
                tags=tags_lookup.get(candidate.id),
            )
            for candidate in candidates
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
