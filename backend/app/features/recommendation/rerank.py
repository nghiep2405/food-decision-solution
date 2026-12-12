"""FINAL-05 v3: AI re-ranks only the deterministic top-K and writes short explanations.

Design (improvement round after the live evaluation of ``final05-rec-v2``):
- The deterministic ``mode_adaptive_v1`` ranking runs first and is always returned first.
- Only the top ``RERANK_TOP_K`` candidates (compact facts) are sent to the LLM.
- The LLM returns an order for at most ``RERANK_TOP_N`` IDs plus one short reason per ID.
- Scores shown to the user stay deterministic. ``agent_only`` uses the LLM order for the top-N;
  ``hybrid`` orders by ``(1 - alpha) * det_score + alpha * rank_score`` with the frozen
  ``agentBlendAlpha`` of the weight profile (no tuning).
- IDs outside the top-K are rejected; reasons with unsupported numeric claims are discarded and the
  deterministic explanation is kept.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from pydantic import Field

from app.data.contracts import ApiModel, Preferences, RankedRestaurant, SearchContext, SearchMode
from app.features.recommendation.agent import RecommendationAgentError
from app.features.recommendation.explanation_guard import reasons_are_supported


RERANK_PROMPT_VERSION = "final05-rerank-v3"
RERANK_TOP_K = 8
RERANK_TOP_N = 5
RERANK_MAX_TOKENS = 320

RERANK_SYSTEM_PROMPT = f"""Bạn sắp xếp lại danh sách quán ăn ĐÃ được thuật toán lọc và chấm điểm sẵn (thứ tự hiện tại là thứ tự của thuật toán).
Chọn tối đa {RERANK_TOP_N} quán phù hợp nhất với yêu cầu, theo thứ tự tốt nhất trước.

Quy tắc:
- Chỉ dùng id có trong "candidates". Không thêm quán mới.
- direct: ưu tiên món khớp và đã xác minh, rồi khoảng cách, giá trong ngân sách, độ tin cậy review.
- recommendation: ưu tiên khớp sở thích/dịp ăn; nếu coldStart thì dựa vào khoảng cách, giá, rating, độ tin cậy review.
- Rating cao nhưng reviewRisk medium/high hoặc ít review thì không được đẩy lên đầu chỉ vì rating.
- Mỗi quán một lý do ngắn (tối đa 18 từ) bằng tiếng Việt, chỉ dùng số liệu có trong dữ liệu; nếu menu "outdated"/"unverified" thì nói rõ là chưa xác minh.

Trả DUY NHẤT JSON: {{"order":["id1","id2"],"why":{{"id1":"...","id2":"..."}}}}"""


class RerankResponse(ApiModel):
    order: list[str] = Field(default_factory=list)
    why: dict[str, str] = Field(default_factory=dict)


class RerankAgentProtocol(Protocol):
    @property
    def model_version(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def rerank(self, search_context: SearchContext, items: list[RankedRestaurant], *, tags_by_restaurant_id: dict[str, list[str]] | None = None) -> RerankResponse: ...


def compact_candidate(item: RankedRestaurant, tags: list[str] | None) -> dict[str, Any]:
    c = item.restaurant
    rs = c.review_summary
    out: dict[str, Any] = {
        "id": c.id,
        "name": c.name,
        "km": round(c.distance_km, 2) if c.distance_km is not None else None,
        "rating": c.rating,
        "reviews": c.review_count,
        "pricePerPerson": c.estimated_price_per_person,
        "menu": c.verification_status.value,
        "open": c.opening_status.value,
        "dishes": [
            {"name": d.name, "price": d.price_min if d.price_min == d.price_max else [d.price_min, d.price_max]}
            for d in c.matching_dishes[:2]
        ],
        "tags": (tags or [])[:4],
        "reviewRisk": (rs.risk_level or rs.status) if rs is not None else None,
    }
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def build_rerank_user_prompt(search_context: SearchContext, items: list[RankedRestaurant], tags_by_restaurant_id: dict[str, list[str]] | None = None) -> str:
    prefs = search_context.preferences or Preferences()
    allowed_prefs = search_context.consent.preferences
    budget = search_context.budget
    request = {
        "mode": search_context.mode.value,
        "query": search_context.query,
        "cuisines": prefs.cuisines if allowed_prefs else [],
        "flavors": prefs.flavors if allowed_prefs else [],
        "occasion": prefs.occasion,
        "coldStart": prefs.is_cold_start,
        "budgetPerPerson": budget.per_person_budget if budget is not None else None,
        "diners": search_context.diner_count,
        "time": search_context.time,
        "minRating": search_context.filters.min_rating,
    }
    request = {k: v for k, v in request.items() if v not in (None, [], "", False)}
    tags = tags_by_restaurant_id or {}
    payload = {"request": request, "candidates": [compact_candidate(it, tags.get(it.restaurant.id)) for it in items]}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class FacultyRerankAgent:
    """Live re-rank agent on the Faculty/OpenAI-compatible Chat Completions API."""

    def __init__(
        self,
        *,
        api_base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._api_base_url = (api_base_url or os.getenv("AI_API_BASE_URL") or os.getenv("FACULTY_API_BASE_URL") or "").rstrip("/")
        self._api_key = api_key or os.getenv("AI_API_KEY") or os.getenv("FACULTY_API_KEY") or ""
        self._model_version = model_name or os.getenv("AI_TEXT_MODEL") or os.getenv("FACULTY_TEXT_MODEL") or "faculty-llm-v1"
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def prompt_version(self) -> str:
        return RERANK_PROMPT_VERSION

    def is_configured(self) -> bool:
        return bool(self._api_base_url and self._api_key)

    def rerank(self, search_context: SearchContext, items: list[RankedRestaurant], *, tags_by_restaurant_id: dict[str, list[str]] | None = None) -> RerankResponse:
        if not self.is_configured():
            raise RecommendationAgentError("AI API credentials (AI_API_BASE_URL / AI_API_KEY) are not configured.")
        endpoint = self._api_base_url if self._api_base_url.endswith("/chat/completions") else f"{self._api_base_url}/chat/completions"
        body = {
            "model": self._model_version,
            "temperature": 0.0,
            "max_tokens": RERANK_MAX_TOKENS,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": RERANK_SYSTEM_PROMPT},
                {"role": "user", "content": build_rerank_user_prompt(search_context, items, tags_by_restaurant_id)},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        try:
            if self._http_client is not None:
                response = self._http_client.post(endpoint, json=body, headers=headers)
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(endpoint, json=body, headers=headers)
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            raise RecommendationAgentError(f"AI rerank request failed: {exc}") from exc
        try:
            return RerankResponse.model_validate(json.loads(payload["choices"][0]["message"]["content"]))
        except Exception as exc:  # noqa: BLE001
            raise RecommendationAgentError(f"AI rerank returned invalid JSON: {exc}") from exc


class FakeRerankAgent:
    """Deterministic fake for tests: keeps the incoming order, optional injected order/failure."""

    def __init__(self, *, order: list[str] | None = None, why: dict[str, str] | None = None, should_fail: bool = False) -> None:
        self._order, self._why, self._fail = order, why or {}, should_fail
        self.call_count = 0

    @property
    def model_version(self) -> str:
        return "fake-rerank-agent-v3"

    @property
    def prompt_version(self) -> str:
        return RERANK_PROMPT_VERSION

    def rerank(self, search_context, items, *, tags_by_restaurant_id=None) -> RerankResponse:  # type: ignore[no-untyped-def]
        self.call_count += 1
        if self._fail:
            raise RecommendationAgentError("Simulated rerank failure")
        order = self._order if self._order is not None else [it.restaurant.id for it in items[:RERANK_TOP_N]]
        return RerankResponse(order=order, why=self._why)


@dataclass(slots=True)
class RerankOutcome:
    items: list[RankedRestaurant]
    rejected_ids: list[str] = field(default_factory=list)
    duplicate_ids: int = 0
    explanations_used: int = 0
    explanations_rejected: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def apply_rerank(
    det_items: list[RankedRestaurant],
    response: RerankResponse,
    search_context: SearchContext,
    *,
    scoring_mode: str = "hybrid",
    alpha: float = 0.25,
    top_k: int = RERANK_TOP_K,
    top_n: int = RERANK_TOP_N,
) -> RerankOutcome:
    """Merge a rerank response into the deterministic list (validated, scores stay deterministic)."""

    head = det_items[:top_k]
    tail = det_items[top_k:]
    allowed = {it.restaurant.id: it for it in head}
    order: list[str] = []
    rejected: list[str] = []
    dup = 0
    for rid in response.order:
        if rid not in allowed:
            rejected.append(rid)
        elif rid in order:
            dup += 1
        else:
            order.append(rid)
    order = order[:top_n]
    warnings = []
    if rejected:
        warnings.append(f"Đã từ chối {len(rejected)} id ngoài top-{top_k}: {', '.join(rejected)}.")

    if scoring_mode == "agent_only":
        chosen = order + [it.restaurant.id for it in head if it.restaurant.id not in order]
        new_head = [allowed[rid] for rid in chosen]
    else:
        k = len(head)

        def rank_score(rid: str) -> float:
            return 100.0 * (1 - order.index(rid) / max(1, k)) if rid in order else 0.0

        new_head = sorted(
            head,
            key=lambda it: (-((1 - alpha) * it.score + alpha * rank_score(it.restaurant.id)), det_items.index(it)),
        )

    used = 0
    rejected_expl: list[dict[str, Any]] = []
    final_head: list[RankedRestaurant] = []
    for it in new_head:
        why = (response.why or {}).get(it.restaurant.id)
        if why and it.restaurant.id in order:
            ok, claims = reasons_are_supported([why], it.restaurant, search_context)
            if ok:
                text = why.strip()
                if it.is_unverified_alternative and not any(k in text.lower() for k in ("chưa xác minh", "lưu ý", "thay thế", "cũ")):
                    text += " • Lưu ý: menu/giá chưa xác minh đầy đủ."
                it = it.model_copy(update={"explanation": text})
                used += 1
            else:
                rejected_expl.append({"restaurantId": it.restaurant.id, "why": why, "claims": [c for c in claims if not c["supported"]]})
        final_head.append(it)
    if rejected_expl:
        warnings.append(f"Đã giữ giải thích của thuật toán cho {len(rejected_expl)} quán vì lý do của AI có số liệu không khớp.")

    final = [it.model_copy(update={"rank": i}) for i, it in enumerate(final_head + tail, start=1)]
    return RerankOutcome(final, rejected, dup, used, rejected_expl, warnings)


def should_rerank(search_context: SearchContext, det_items: list[RankedRestaurant]) -> bool:
    """Only re-rank the default ordering with at least two candidates."""

    return (search_context.filters.sort_by or "recommended").lower() == "recommended" and len(det_items) >= 2


__all__ = [
    "FacultyRerankAgent",
    "FakeRerankAgent",
    "RERANK_MAX_TOKENS",
    "RERANK_PROMPT_VERSION",
    "RERANK_SYSTEM_PROMPT",
    "RERANK_TOP_K",
    "RERANK_TOP_N",
    "RerankAgentProtocol",
    "RerankOutcome",
    "RerankResponse",
    "apply_rerank",
    "build_rerank_user_prompt",
    "compact_candidate",
    "should_rerank",
]
