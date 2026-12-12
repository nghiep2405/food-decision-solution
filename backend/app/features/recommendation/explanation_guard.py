"""Explanation fact guard: checks numeric claims (rating, distance, price, review count) in
agent-written reasons against the candidate facts that were sent to the agent.

Used in production by the rerank refinement (FINAL-05 v3) and by the live evaluations.
"""

from __future__ import annotations

import re
from typing import Any

from app.data.contracts import RestaurantCandidate, SearchContext


_RATING_RE = re.compile(r"(\d(?:[.,]\d{1,2})?)\s*(?:★|⭐|sao|/\s*5|điểm)", re.IGNORECASE)
_RATING_RE2 = re.compile(r"(?:rating|đánh giá|điểm)\s*(?:là|:|=|cao|đạt|tốt)?\s*\(?\s*(\d[.,]\d{1,2})", re.IGNORECASE)
_KM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*km\b", re.IGNORECASE)
_M_RE = re.compile(r"(\d{2,4})\s*m\b")
_PRICE_RE = re.compile(r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(k\b|nghìn|ngàn|đ\b|đồng|vnđ|vnd)", re.IGNORECASE)
_REVIEW_RE = re.compile(r"(\d+)\s*(?:lượt đánh giá|đánh giá|review|lượt)", re.IGNORECASE)


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _price_value(num: str, unit: str) -> float:
    unit = unit.lower()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", num):
        return float(re.sub(r"[.,]", "", num))
    v = _num(num)
    if unit in ("k", "nghìn", "ngàn"):
        return v * 1000
    return v


def fact_check_reasons(reasons: list[str], cand: RestaurantCandidate, ctx: SearchContext) -> list[dict[str, Any]]:
    """Return a list of numeric claims with supported/unsupported verdicts."""

    claims: list[dict[str, Any]] = []
    known_prices: set[float] = set()
    if cand.estimated_price_per_person is not None:
        known_prices.add(float(cand.estimated_price_per_person))
    for d in cand.matching_dishes:
        for p in (d.price_min, d.price_max):
            if p is not None:
                known_prices.add(float(p))
    b = ctx.budget
    if b is not None:
        for p in (b.amount, b.per_person_budget, b.total_budget):
            if p is not None:
                known_prices.add(float(p))
    radius = ctx.search_area.radius_km if ctx.search_area is not None else None
    min_rating = ctx.filters.min_rating

    for reason in reasons:
        text = reason or ""
        seen_spans: list[tuple[int, int]] = []
        for m in list(_RATING_RE.finditer(text)) + list(_RATING_RE2.finditer(text)):
            if any(a <= m.start(1) < z for a, z in seen_spans):
                continue
            seen_spans.append((m.start(1), m.end(1)))
            v = _num(m.group(1))
            if v > 5:
                continue
            ok = (cand.rating is not None and abs(v - cand.rating) <= 0.05) or (
                min_rating is not None and abs(v - min_rating) <= 0.01
            )
            claims.append({"type": "rating", "value": v, "actual": cand.rating, "supported": ok, "reason": text})
        for m in _KM_RE.finditer(text):
            v = _num(m.group(1))
            d = cand.distance_km
            ok = (d is not None and abs(v - d) <= max(0.15, 0.1 * d)) or (radius is not None and abs(v - radius) <= 0.01)
            claims.append({"type": "distance", "value": v, "actual": d, "supported": ok, "reason": text})
        for m in _M_RE.finditer(text):
            v = int(m.group(1)) / 1000.0
            d = cand.distance_km
            ok = d is not None and abs(v - d) <= max(0.15, 0.1 * d)
            claims.append({"type": "distance", "value": v, "actual": d, "supported": ok, "reason": text})
        for m in _PRICE_RE.finditer(text):
            v = _price_value(m.group(1), m.group(2))
            if v < 1000:  # e.g. "4.5 đ…" noise
                continue
            ok = any(abs(v - p) <= 1000 for p in known_prices)
            claims.append({"type": "price", "value": v, "actual": sorted(known_prices), "supported": ok, "reason": text})
        for m in _REVIEW_RE.finditer(text):
            v = int(m.group(1))
            if v <= 5:
                continue
            ok = cand.review_count is not None and v == cand.review_count
            claims.append({"type": "reviewCount", "value": v, "actual": cand.review_count, "supported": ok, "reason": text})
    return claims


def reasons_are_supported(reasons: list[str], cand: RestaurantCandidate, ctx: SearchContext) -> tuple[bool, list[dict[str, Any]]]:
    claims = fact_check_reasons(reasons, cand, ctx)
    return all(c["supported"] for c in claims), claims
