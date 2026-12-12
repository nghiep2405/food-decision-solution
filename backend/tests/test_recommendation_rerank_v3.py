"""Tests for FINAL-05 v3: deterministic-first + AI re-rank of the top-K (no network)."""

from __future__ import annotations

import json
import time

import pytest

from app.data.contracts import SearchContext
from app.data.database import connect_database, initialize_database
from app.features.recommendation.evaluation.dataset_builder import BENCHMARK_JSON_PATH, seed_evaluation_database
from app.features.recommendation.refinement_store import RefinementStore
from app.features.recommendation.rerank import (
    RERANK_TOP_K,
    FakeRerankAgent,
    apply_rerank,
    build_rerank_user_prompt,
)
from app.features.recommendation.service import RecommendationService


@pytest.fixture
def eval_connection(tmp_path):
    db = tmp_path / "rerank.db"
    initialize_database(db)
    conn = connect_database(db)
    seed_evaluation_database(conn)
    try:
        yield conn
    finally:
        conn.close()


def _ctx(case_id: str) -> SearchContext:
    cases = json.loads(BENCHMARK_JSON_PATH.read_text(encoding="utf-8"))
    return SearchContext.model_validate(next(c for c in cases if c["id"] == case_id)["searchContext"])


def _det(conn, ctx):
    svc = RecommendationService(connection=conn, scoring_mode="deterministic", persist_runs=False)
    return svc, svc.recommend_with_metadata(ctx)


def test_prompt_contains_only_top_k_compact_candidates(eval_connection):
    ctx = _ctx("REC-TEST-02")
    svc, det = _det(eval_connection, ctx)
    prompt = json.loads(build_rerank_user_prompt(ctx, list(det.items[:RERANK_TOP_K])))
    assert len(prompt["candidates"]) == min(RERANK_TOP_K, len(det.items))
    assert set(prompt["candidates"][0]).issubset({"id", "name", "km", "rating", "reviews", "pricePerPerson", "menu", "open", "dishes", "tags", "reviewRisk"})


def test_apply_rerank_rejects_ids_outside_top_k_and_keeps_det_scores(eval_connection):
    ctx = _ctx("REC-TEST-02")
    _svc, det = _det(eval_connection, ctx)
    items = list(det.items)
    outside = items[RERANK_TOP_K].restaurant.id if len(items) > RERANK_TOP_K else "outside"
    second = items[1].restaurant.id
    resp = FakeRerankAgent(order=["ghost-id", outside, second, second]).rerank(ctx, items)
    out = apply_rerank(items, resp, ctx, scoring_mode="agent_only")
    assert "ghost-id" in out.rejected_ids and outside in out.rejected_ids
    assert out.duplicate_ids == 1
    assert out.items[0].restaurant.id == second
    det_scores = {it.restaurant.id: it.score for it in items}
    assert all(it.score == det_scores[it.restaurant.id] for it in out.items)
    assert [it.rank for it in out.items] == list(range(1, len(items) + 1))
    assert {it.restaurant.id for it in out.items} == {it.restaurant.id for it in items}


def test_unsupported_numeric_reason_is_discarded(eval_connection):
    ctx = _ctx("DIR-TEST-01")
    _svc, det = _det(eval_connection, ctx)
    items = list(det.items)
    top = items[0].restaurant
    resp = FakeRerankAgent(order=[top.id], why={top.id: "Rating 1.2 sao, cách 42 km"}).rerank(ctx, items)
    out = apply_rerank(items, resp, ctx, scoring_mode="agent_only")
    assert out.explanations_rejected and out.items[0].explanation == items[0].explanation


def test_refinement_failure_keeps_deterministic(eval_connection):
    ctx = _ctx("REC-TEST-02")
    svc, det = _det(eval_connection, ctx)
    ref = svc.refine_with_rerank(ctx, det, rerank_agent=FakeRerankAgent(should_fail=True))
    assert ref.status == "failed"
    assert [i.restaurant.id for i in ref.items] == [i.restaurant.id for i in det.items]


def test_progressive_returns_deterministic_then_refinement(eval_connection):
    ctx = _ctx("REC-TEST-02")
    store = RefinementStore(max_workers=1)
    svc = RecommendationService(connection=eval_connection, persist_runs=False)
    _s, det = _det(eval_connection, ctx)
    reversed_top = [it.restaurant.id for it in det.items[:5]][::-1]
    prog = svc.recommend_progressive(ctx, rerank_agent=FakeRerankAgent(order=reversed_top), store=store)
    assert prog.refinement_status == "pending" and prog.result.metadata.used_agent is False
    assert [i.restaurant.id for i in prog.result.items] == [i.restaurant.id for i in det.items]
    for _ in range(100):
        known, res = store.get(prog.refinement_id)
        if res is not None:
            break
        time.sleep(0.02)
    assert known and res.status == "done"
    assert len(res.items) == len(det.items)


def test_single_candidate_skips_ai(eval_connection):
    ctx = _ctx("DIR-TEST-06")
    svc = RecommendationService(connection=eval_connection, persist_runs=False)
    agent = FakeRerankAgent()
    prog = svc.recommend_progressive(ctx, rerank_agent=agent, store=RefinementStore(max_workers=1))
    assert prog.refinement_status == "skipped" and agent.call_count == 0
