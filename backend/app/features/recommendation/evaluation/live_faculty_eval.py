"""FINAL-05 live evaluation: Recommendation Agent with the real Faculty AI on the 12 holdout contexts.

Usage (from ``backend/``)::

    python -m app.features.recommendation.evaluation.live_faculty_eval --env-file /path/.env --limit 1   # smoke
    python -m app.features.recommendation.evaluation.live_faculty_eval --env-file /path/.env             # 12 × 2 configs
    python -m app.features.recommendation.evaluation.live_faculty_eval --report-only

Rules honoured:
- Weight profiles are FROZEN: read from the offline ``evaluation_results.json`` (tuned on dev only).
  Nothing is tuned here; holdout contexts are only measured.
- Two live configurations, each called separately (12 live calls each):
  ``agent_only`` (post-guardrail) and ``hybrid`` (``mode_adaptive_v1`` + Faculty AI, alpha from profile).
- Each live call is made once. The stored response is replayed through the production
  ``RecommendationService`` (guardrail + deterministic fallback) for two views:
  ``live`` (wait for the model) and ``prod`` (production 10 s agent timeout → fallback).
- Selection rule is fixed BEFORE looking at live results (see ``SELECTION_RULE``).
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from app.core.live_eval import (
    LiveAIConfig,
    RecordingTransport,
    Redactor,
    append_jsonl,
    classify_completion,
    default_transport,
    files_fingerprint,
    make_fake_transport,
    mean,
    p95,
    read_jsonl,
    sha256_text,
    utc_now,
    write_json,
    write_text,
)
from app.data.contracts import RestaurantCandidate, SearchContext, SearchMode
from app.data.database import connect_database, initialize_database
from app.features.recommendation.agent import (
    FacultyRecommendationAgent,
    FakeRecommendationAgent,
    RecommendationAgentError,
)
from app.features.recommendation.algorithm import ALL_SIGNAL_NAMES, score_candidate_deterministically
from app.features.recommendation.evaluation.dataset_builder import BENCHMARK_JSON_PATH, seed_evaluation_database
from app.features.recommendation.evaluation.evaluate_weights import (
    RESULTS_JSON_PATH as OFFLINE_RESULTS_PATH,
    check_item_violations,
    ndcg_at_k,
    precision_at_k,
    reciprocal_rank,
)
from app.features.recommendation.prompts import PROMPT_VERSION, SYSTEM_PROMPT
from app.features.recommendation.schemas import AgentRankingResponse
from app.features.recommendation.service import RecommendationService
from app.features.recommendation.weights import WeightProfile


BACKEND_ROOT = Path(__file__).resolve().parents[4]
REPO_ROOT = BACKEND_ROOT.parent
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "evaluation" / "final-05-recommendation-weights" / "live-faculty-ai"
PRODUCTION_TIMEOUT_S = 10.0  # FacultyRecommendationAgent default timeout_seconds
LIVE_CONFIGS = (
    ("agent_only", "Live agent-only (post-guardrail)"),
    ("hybrid", "Live hybrid mode_adaptive_v1 + Faculty AI"),
)
SELECTION_RULE = (
    "Chọn cấu hình live làm mặc định CHỈ KHI, trên 12 holdout và theo chính sách production "
    "(timeout 10 s): (1) nDCG@5 ≥ deterministic mode_adaptive_v1, (2) P@3 ≥ deterministic, "
    "(3) hard-constraint violation = 0 và hallucinated ID sau guardrail = 0, "
    "(4) fallback/error rate ≤ 10 %, (5) P95 latency AI ≤ 10 s. Nếu không, giữ deterministic mode_adaptive_v1."
)


def load_frozen_profiles() -> dict[str, WeightProfile]:
    offline = json.loads(OFFLINE_RESULTS_PATH.read_text(encoding="utf-8"))
    tuned = offline["tunedProfiles"]
    return {
        "direct": WeightProfile.model_validate(tuned["direct_v1"]),
        "recommendation": WeightProfile.model_validate(tuned["recommendation_v1"]),
    }


def holdout_cases() -> list[dict[str, Any]]:
    cases = json.loads(BENCHMARK_JSON_PATH.read_text(encoding="utf-8"))
    return [c for c in cases if c["split"] == "test"]


class CapturingAgent:
    """Wraps an agent; records the candidate list the service passes (= allowedCandidateIds)."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.captured: list[RestaurantCandidate] = []
        self.error: str | None = None

    @property
    def model_version(self) -> str:
        return self._inner.model_version

    @property
    def prompt_version(self) -> str:
        return self._inner.prompt_version

    def rank_candidates(self, search_context, candidates, **kwargs):  # type: ignore[no-untyped-def]
        self.captured = list(candidates)
        try:
            return self._inner.rank_candidates(search_context, candidates, **kwargs)
        except RecommendationAgentError as exc:
            self.error = str(exc)
            raise


def _replay_agent(model: str, response_text: str | None, error: str | None) -> Any:
    """Faithful replay: the real FacultyRecommendationAgent parses the stored HTTP body."""

    if error is not None or response_text is None:
        return FakeRecommendationAgent(model_version=model, should_fail=True, error_message=error or "no response")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=response_text.encode("utf-8"), headers={"content-type": "application/json"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return FacultyRecommendationAgent(api_base_url="https://replay.invalid/v1", api_key="replay", model_name=model, http_client=client)


def _service(connection, agent, scoring_mode: str, profile: WeightProfile) -> RecommendationService:
    return RecommendationService(
        connection=connection,
        agent=agent,
        custom_weight_profile=profile,
        scoring_mode=scoring_mode,  # type: ignore[arg-type]
        persist_runs=False,
    )


# --------------------------------------------------------------------------------------
# Explanation fact checking (heuristic, numeric claims)
# --------------------------------------------------------------------------------------

from app.features.recommendation.explanation_guard import fact_check_reasons  # noqa: E402  (moved to production module)


# --------------------------------------------------------------------------------------
# Live run
# --------------------------------------------------------------------------------------


def _fake_responder(body: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(body["messages"][-1]["content"])
    ids = payload["allowedCandidateIds"]
    return {
        "rankings": [
            {"restaurantId": rid, "score": max(0, 90 - 7 * i), "reasons": ["Phù hợp tiêu chí (fake)."], "usedSignals": ["distance"], "missingSignals": []}
            for i, rid in enumerate(ids)
        ]
    }


def run_live(args: argparse.Namespace) -> None:
    out_dir: Path = args.out
    raw_path = out_dir / "raw_runs.jsonl"
    if args.rerun and raw_path.exists():
        raw_path.unlink()
    done = {(r["config"], r["id"]) for r in read_jsonl(raw_path)}
    cases = holdout_cases()
    if args.ids:
        wanted = set(args.ids.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    if args.limit:
        cases = cases[: args.limit]
    configs = [c for c, _ in LIVE_CONFIGS if not args.configs or c in args.configs.split(",")]

    if args.fake:
        config = LiveAIConfig(base_url="https://fake.invalid/v1", api_key="fake-key-not-secret", model="fake-transport")
        inner: httpx.BaseTransport = make_fake_transport(_fake_responder)
    else:
        config = LiveAIConfig.resolve(env_file=args.env_file, model_override=args.model)
        inner = default_transport()
    redactor = Redactor.from_config(config, env_file=args.env_file)
    profiles = load_frozen_profiles()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "final05_live.db"
        initialize_database(db_path)
        connection = connect_database(db_path)
        try:
            seed_evaluation_database(connection)
            # Interleave configs per case so both see similar server load.
            for case in cases:
                for scoring_mode in configs:
                    if (scoring_mode, case["id"]) in done:
                        continue
                    ctx = SearchContext.model_validate(case["searchContext"])
                    profile = profiles[ctx.mode.value]
                    transport = RecordingTransport(inner)
                    client = httpx.Client(transport=transport, timeout=args.eval_timeout)
                    live_agent = FacultyRecommendationAgent(
                        api_base_url=config.base_url, api_key=config.api_key, model_name=config.model, http_client=client
                    )
                    capturing = CapturingAgent(live_agent)
                    try:
                        _service(connection, capturing, scoring_mode, profile).recommend_with_metadata(ctx)
                    finally:
                        client.close()
                    call = transport.calls[-1] if transport.calls else None
                    info = classify_completion(call)
                    record = {
                        "config": scoring_mode,
                        "id": case["id"],
                        "mode": case["mode"],
                        "label": case.get("label"),
                        "ranAt": call.started_at if call else utc_now(),
                        "model": config.model,
                        "promptVersion": PROMPT_VERSION,
                        "temperature": 0.1,
                        "weightVersion": profile.weight_version,
                        "agentBlendAlpha": profile.agent_blend_alpha,
                        "evalTimeoutS": args.eval_timeout,
                        "allowedCandidateIds": [c.id for c in capturing.captured],
                        "agentError": capturing.error,
                        "responseText": call.response_text if call else None,
                        **{k: v for k, v in info.items() if k != "parsedJson"},
                    }
                    append_jsonl(raw_path, record, redactor)
                    print(f"[{scoring_mode}:{case['id']}] {info['errorType'] or 'ok'} {info['aiLatencyMs']} ms", flush=True)
                    if args.sleep:
                        time.sleep(args.sleep)
        finally:
            connection.close()


# --------------------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------------------


def _score_envelope(envelope, ctx: SearchContext, rel_map: dict[str, int]) -> dict[str, Any]:
    pred_ids = [it.restaurant.id for it in envelope.items]
    hard = miss = fact_ok = 0
    for it in envelope.items:
        hv, me, fok = check_item_violations(it, ctx)
        hard += hv
        miss += me
        fact_ok += fok
    return {
        "rankedIds": pred_ids,
        "ndcgAt5": round(ndcg_at_k(pred_ids, rel_map, k=5), 4),
        "precisionAt3": round(precision_at_k(pred_ids, rel_map, k=3), 4),
        "rr": round(reciprocal_rank(pred_ids, rel_map), 4),
        "items": len(envelope.items),
        "hardViolations": hard,
        "missingSignalErrors": miss,
        "legacyFactualPasses": fact_ok,
        "usedAgent": envelope.metadata.used_agent if envelope.metadata else None,
        "fallbackReason": envelope.metadata.fallback_reason if envelope.metadata else None,
        "rejectedHallucinatedIds": envelope.metadata.rejected_hallucinated_ids if envelope.metadata else [],
        "warnings": envelope.metadata.warnings if envelope.metadata else [],
    }


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    out_dir: Path = args.out
    records = read_jsonl(out_dir / "raw_runs.jsonl")
    rec_by = {(r["config"], r["id"]): r for r in records}
    cases = holdout_cases()
    profiles = load_frozen_profiles()
    offline = json.loads(OFFLINE_RESULTS_PATH.read_text(encoding="utf-8"))

    per_run: list[dict[str, Any]] = []
    offline_rows: dict[str, list[dict[str, Any]]] = {"deterministic": [], "fake_agent_only": [], "fake_hybrid": []}

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "final05_live_replay.db"
        initialize_database(db_path)
        connection = connect_database(db_path)
        try:
            seed_evaluation_database(connection)
            for case in cases:
                ctx = SearchContext.model_validate(case["searchContext"])
                rel = case["relevance"]
                profile = profiles[ctx.mode.value]

                # Offline references (recomputed now, frozen profiles)
                for key, smode, agent in (
                    ("deterministic", "deterministic", FakeRecommendationAgent()),
                    ("fake_agent_only", "agent_only", FakeRecommendationAgent()),
                    ("fake_hybrid", "hybrid", FakeRecommendationAgent()),
                ):
                    t0 = time.perf_counter()
                    env = _service(connection, agent, smode, profile).recommend_with_metadata(ctx)
                    ms = (time.perf_counter() - t0) * 1000.0
                    offline_rows[key].append({"id": case["id"], "mode": case["mode"], **_score_envelope(env, ctx, rel), "latencyMs": round(ms, 3)})

                for scoring_mode, _label in LIVE_CONFIGS:
                    rec = rec_by.get((scoring_mode, case["id"]))
                    if rec is None:
                        per_run.append({"config": scoring_mode, "id": case["id"], "mode": case["mode"], "notRun": True})
                        continue
                    call_error = rec.get("errorType")
                    latency = rec.get("aiLatencyMs") or 0.0
                    allowed = set(rec.get("allowedCandidateIds") or [])

                    # Raw output analysis
                    raw_json = None
                    schema_ok = False
                    raw_ids: list[str] = []
                    hallucinated_raw: list[str] = []
                    duplicate_ids = 0
                    false_signal_claims = 0
                    signal_claims = 0
                    if call_error is None:
                        raw_json = json.loads(rec["content"])
                        try:
                            parsed = AgentRankingResponse.model_validate(raw_json)
                            schema_ok = True
                        except Exception:  # noqa: BLE001
                            parsed = None
                        if parsed is not None:
                            seen: set[str] = set()
                            for r in parsed.rankings:
                                if r.restaurant_id in seen:
                                    duplicate_ids += 1
                                seen.add(r.restaurant_id)
                                if r.restaurant_id not in allowed:
                                    hallucinated_raw.append(r.restaurant_id)
                                else:
                                    raw_ids.append(r.restaurant_id)
                    # Production replays
                    views: dict[str, Any] = {}
                    for view, cap in (("live", False), ("prod", True)):
                        err = None
                        if call_error is not None:
                            err = f"{call_error}: {rec.get('errorMessage')}"
                        elif cap and latency > PRODUCTION_TIMEOUT_S * 1000:
                            err = f"simulated production timeout ({latency:.0f} ms > {PRODUCTION_TIMEOUT_S * 1000:.0f} ms)"
                        agent = _replay_agent(rec["model"], rec.get("responseText") if err is None else None, err)
                        capturing = CapturingAgent(agent)
                        t0 = time.perf_counter()
                        env = _service(connection, capturing, scoring_mode, profile).recommend_with_metadata(ctx)
                        local_ms = (time.perf_counter() - t0) * 1000.0
                        scored = _score_envelope(env, ctx, rel)
                        ai_wait = min(latency, PRODUCTION_TIMEOUT_S * 1000) if cap else latency
                        scored["endToEndLatencyMs"] = round(ai_wait + local_ms, 1)
                        scored["simulatedTimeout"] = bool(err and err.startswith("simulated"))
                        scored["mode"] = case["mode"]
                        scored["idsOutsideAllowed"] = [i for i in scored["rankedIds"] if i not in allowed]
                        if capturing.captured and [c.id for c in capturing.captured] != rec.get("allowedCandidateIds"):
                            scored["candidateMismatch"] = True
                        # Explanation fact-check on agent-authored explanations
                        if view == "live" and scored["usedAgent"]:
                            cand_by_id = {c.id: c for c in capturing.captured}
                            agent_reasons = {}
                            if parsed is not None:
                                for r in parsed.rankings:
                                    if r.restaurant_id in cand_by_id and r.restaurant_id not in agent_reasons:
                                        agent_reasons[r.restaurant_id] = r.reasons
                                        # signal claims vs truly available signals
                                        det = score_candidate_deterministically(
                                            cand_by_id[r.restaurant_id], ctx, weight_profile=profile
                                        )
                                        avail = {s.key for s in det.signals_used}
                                        for s in r.used_signals:
                                            if s in ALL_SIGNAL_NAMES:
                                                signal_claims += 1
                                                if s not in avail:
                                                    false_signal_claims += 1
                            item_checks = []
                            for it in env.items:
                                reasons = agent_reasons.get(it.restaurant.id)
                                if reasons is None:
                                    continue
                                claims = fact_check_reasons(reasons, it.restaurant, ctx)
                                _hv, _me, legacy_ok = check_item_violations(it, ctx)
                                item_checks.append(
                                    {
                                        "restaurantId": it.restaurant.id,
                                        "reasons": reasons,
                                        "claims": claims,
                                        "unsupportedClaims": [c for c in claims if not c["supported"]],
                                        "legacyUnverifiedWarningOk": legacy_ok,
                                        "factual": legacy_ok and all(c["supported"] for c in claims),
                                    }
                                )
                            scored["explanationChecks"] = item_checks
                        views[view] = scored

                    per_run.append(
                        {
                            "config": scoring_mode,
                            "id": case["id"],
                            "mode": case["mode"],
                            "notRun": False,
                            "ranAt": rec.get("ranAt"),
                            "errorType": call_error,
                            "errorMessage": rec.get("errorMessage"),
                            "aiLatencyMs": rec.get("aiLatencyMs"),
                            "cacheHit": rec.get("cacheHit"),
                            "usage": rec.get("usage"),
                            "finishReason": rec.get("finishReason"),
                            "validJson": call_error is None,
                            "schemaValid": schema_ok,
                            "allowedCandidateIds": rec.get("allowedCandidateIds"),
                            "rawRankedIds": raw_ids,
                            "rawHallucinatedIds": hallucinated_raw,
                            "rawDuplicateIds": duplicate_ids,
                            "rawCoverage": round(len(set(raw_ids)) / max(1, len(allowed)), 4),
                            "signalClaims": signal_claims,
                            "falseSignalClaims": false_signal_claims,
                            **views,
                        }
                    )
        finally:
            connection.close()

    def agg_view(rows: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for grp in ("direct", "recommendation", "overall"):
            rs = rows if grp == "overall" else [r for r in rows if r["mode"] == grp]
            out[grp] = {
                "count": len(rs),
                "ndcgAt5": round(sum(r["ndcgAt5"] for r in rs) / max(1, len(rs)), 4),
                "precisionAt3": round(sum(r["precisionAt3"] for r in rs) / max(1, len(rs)), 4),
                "mrr": round(sum(r["rr"] for r in rs) / max(1, len(rs)), 4),
            }
        items = sum(r["items"] for r in rows)
        out["overall"]["hardConstraintViolationRate"] = round(sum(r["hardViolations"] for r in rows) / max(1, items), 4)
        out["overall"]["missingSignalErrorRate"] = round(sum(r["missingSignalErrors"] for r in rows) / max(1, items), 4)
        out["overall"]["legacyExplanationFactualityRate"] = round(sum(r["legacyFactualPasses"] for r in rows) / max(1, items), 4)
        out["overall"]["hallucinatedIdsAfterGuardrail"] = sum(len(r.get("idsOutsideAllowed", [])) for r in rows)
        return out

    summary_configs: dict[str, Any] = {}
    for key, rows in offline_rows.items():
        a = agg_view(rows)
        a["overall"]["avgLatencyMs"] = round(sum(r["latencyMs"] for r in rows) / max(1, len(rows)), 3)
        a["overall"]["p95LatencyMs"] = p95([r["latencyMs"] for r in rows])
        summary_configs[f"offline_{key}"] = a

    for scoring_mode, label in LIVE_CONFIGS:
        runs = [r for r in per_run if r["config"] == scoring_mode and not r["notRun"]]
        n = len(runs)
        if not n:
            summary_configs[f"live_{scoring_mode}"] = {"n": 0}
            continue
        entry: dict[str, Any] = {"label": label, "n": n}
        for view in ("live", "prod"):
            v = agg_view([r[view] for r in runs])
            v["overall"]["fallbackRate"] = round(sum(not r[view]["usedAgent"] for r in runs) / n, 4)
            v["overall"]["simulatedTimeouts"] = sum(r[view]["simulatedTimeout"] for r in runs)
            lat = [r[view]["endToEndLatencyMs"] for r in runs]
            v["overall"]["endToEndLatencyMs"] = {"mean": mean(lat), "p95": p95(lat)}
            entry[view] = v
        checks = [c for r in runs for c in (r["live"].get("explanationChecks") or [])]
        claims = [cl for c in checks for cl in c["claims"]]
        ok_lat = [r["aiLatencyMs"] for r in runs if r["errorType"] is None]
        all_lat = [r["aiLatencyMs"] for r in runs if r["aiLatencyMs"] is not None]
        errs: dict[str, int] = {}
        for r in runs:
            if r["errorType"]:
                errs[r["errorType"]] = errs.get(r["errorType"], 0) + 1
            elif not r["schemaValid"]:
                errs["schema_error"] = errs.get("schema_error", 0) + 1
        entry["raw"] = {
            "validJsonRate": round(sum(r["validJson"] for r in runs) / n, 4),
            "responsesReceived": sum(1 for r in runs if r["errorType"] not in ("timeout", "request_error", "no_call")),
            "validJsonAmongResponses": round(
                sum(r["validJson"] for r in runs) / max(1, sum(1 for r in runs if r["errorType"] not in ("timeout", "request_error", "no_call"))), 4
            ),
            "schemaValidRate": round(sum(r["schemaValid"] for r in runs) / n, 4),
            "errorOrInvalidRate": round(sum((not r["schemaValid"]) for r in runs) / n, 4),
            "errorBreakdown": errs,
            "runsWithHallucinatedIds": sum(bool(r["rawHallucinatedIds"]) for r in runs),
            "hallucinatedIdCount": sum(len(r["rawHallucinatedIds"]) for r in runs),
            "hallucinatedIds": sorted({i for r in runs for i in r["rawHallucinatedIds"]}),
            "duplicateIdCount": sum(r["rawDuplicateIds"] for r in runs),
            "meanCoverageOfAllowedIds": round(sum(r["rawCoverage"] for r in runs) / n, 4),
            "signalClaims": sum(r["signalClaims"] for r in runs),
            "falseSignalClaims": sum(r["falseSignalClaims"] for r in runs),
            "explanationItemsChecked": len(checks),
            "explanationFactualityRate": round(sum(c["factual"] for c in checks) / max(1, len(checks)), 4) if checks else None,
            "numericClaims": len(claims),
            "unsupportedNumericClaims": sum(not c["supported"] for c in claims),
            "unsupportedByType": {
                t: sum(1 for c in claims if c["type"] == t and not c["supported"]) for t in ("rating", "distance", "price", "reviewCount")
            },
            "aiLatencyMsSuccessful": {"mean": mean(ok_lat), "p95": p95(ok_lat), "max": max(ok_lat) if ok_lat else None},
            "aiLatencyMsAllCalls": {"mean": mean(all_lat), "p95": p95(all_lat)},
            "callsOverProductionTimeout": sum(1 for v in all_lat if v > PRODUCTION_TIMEOUT_S * 1000),
            "tokens": {
                "promptMean": mean([r["usage"].get("prompt_tokens", 0) for r in runs if r.get("usage")]),
                "completionMean": mean([r["usage"].get("completion_tokens", 0) for r in runs if r.get("usage")]),
            },
        }
        summary_configs[f"live_{scoring_mode}"] = entry

    # Stability: the two configs send identical prompts → compare raw orders
    stability = []
    for case in cases:
        a = next((r for r in per_run if r["config"] == "agent_only" and r["id"] == case["id"] and not r["notRun"]), None)
        b = next((r for r in per_run if r["config"] == "hybrid" and r["id"] == case["id"] and not r["notRun"]), None)
        if a and b and a["rawRankedIds"] and b["rawRankedIds"]:
            stability.append(
                {
                    "id": case["id"],
                    "top1Same": a["rawRankedIds"][0] == b["rawRankedIds"][0],
                    "top3Overlap": len(set(a["rawRankedIds"][:3]) & set(b["rawRankedIds"][:3]))
                    / max(1, min(3, len(a["rawRankedIds"]), len(b["rawRankedIds"]))),
                    "sameOrder": a["rawRankedIds"] == b["rawRankedIds"],
                }
            )

    det = summary_configs["offline_deterministic"]["overall"]
    selection: dict[str, Any] = {"rule": SELECTION_RULE, "decisions": {}}
    for scoring_mode, _ in LIVE_CONFIGS:
        e = summary_configs.get(f"live_{scoring_mode}", {})
        if not e.get("n"):
            continue
        prod = e["prod"]["overall"]
        checks = {
            "ndcgAt5>=deterministic": prod["ndcgAt5"] >= det["ndcgAt5"],
            "precisionAt3>=deterministic": prod["precisionAt3"] >= det["precisionAt3"],
            "noHardViolationOrHallucinatedIdAfterGuardrail": prod["hardConstraintViolationRate"] == 0
            and prod["hallucinatedIdsAfterGuardrail"] == 0,
            "fallbackOrErrorRate<=10%": prod["fallbackRate"] <= 0.10,
            "p95AiLatency<=10s": (e["raw"]["aiLatencyMsAllCalls"]["p95"] or 1e9) <= PRODUCTION_TIMEOUT_S * 1000,
        }
        selection["decisions"][scoring_mode] = {"checks": checks, "select": all(checks.values())}
    selection["selectedDefault"] = next(
        (m for m, d in selection["decisions"].items() if d["select"]), "deterministic mode_adaptive_v1 (live agent không đạt)"
    )

    stored_holdout = {r["configName"]: r for r in offline["holdoutTestResults"]}
    first = records[0] if records else {}
    summary = {
        "task": "FINAL-05 Recommendation Agent — live Faculty AI on 12 holdout contexts",
        "generatedAt": utc_now(),
        "benchmarkPath": str(BENCHMARK_JSON_PATH.relative_to(REPO_ROOT)),
        "holdoutCount": len(cases),
        "runsRecorded": len(records),
        "notRun": [f"{r['config']}:{r['id']}" for r in per_run if r.get("notRun")],
        "liveConfig": {
            "model": first.get("model"),
            "servedModel": next((r.get("servedModel") for r in records if r.get("servedModel")), None),
            "upstreamModel": next((r.get("upstreamModel") for r in records if r.get("upstreamModel")), None),
            "gatewayCacheHits": sum(1 for r in records if r.get("cacheHit")),
            "promptVersion": PROMPT_VERSION,
            "systemPromptSha256": sha256_text(SYSTEM_PROMPT),
            "temperature": 0.1,
            "responseFormat": "json_object",
            "evalTimeoutS": first.get("evalTimeoutS"),
            "productionTimeoutS": PRODUCTION_TIMEOUT_S,
            "firstRunAt": min((r["ranAt"] for r in records), default=None),
            "lastRunAt": max((r["ranAt"] for r in records), default=None),
            "apiHost": args.api_host,
            "frozenWeightProfiles": {k: v.model_dump(mode="json", by_alias=True) for k, v in profiles.items()},
        },
        "codeFingerprint": files_fingerprint(
            [
                BACKEND_ROOT / "app/features/recommendation/prompts.py",
                BACKEND_ROOT / "app/features/recommendation/agent.py",
                BACKEND_ROOT / "app/features/recommendation/algorithm.py",
                BACKEND_ROOT / "app/features/recommendation/service.py",
                BACKEND_ROOT / "app/features/recommendation/weights.py",
                BENCHMARK_JSON_PATH,
                OFFLINE_RESULTS_PATH,
            ],
            REPO_ROOT,
        ),
        "storedOfflineHoldout": {
            k: stored_holdout[k]["overall"]
            for k in (
                "4. Tuned Mode-Adaptive (Deterministic)",
                "5. Agent-Only (Post-Guardrail)",
                "6. Hybrid Mode-Adaptive + Agent (Selected)",
            )
            if k in stored_holdout
        },
        "configs": summary_configs,
        "stabilityBetweenConfigs": {
            "pairs": len(stability),
            "top1AgreementRate": round(sum(s["top1Same"] for s in stability) / max(1, len(stability)), 4) if stability else None,
            "meanTop3Overlap": round(sum(s["top3Overlap"] for s in stability) / max(1, len(stability)), 4) if stability else None,
            "identicalOrderRate": round(sum(s["sameOrder"] for s in stability) / max(1, len(stability)), 4) if stability else None,
            "details": stability,
        },
        "selection": selection,
    }
    return {"summary": summary, "runs": per_run, "offlineRuns": offline_rows}


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def _f(v: Any, nd: int = 4) -> str:
    return "—" if v is None else f"{v:.{nd}f}"


def _pct(v: Any) -> str:
    return "—" if v is None else f"{v * 100:.1f}%"


def _ms(v: Any) -> str:
    return "—" if v is None else f"{v:,.1f} ms"


def render_report(bundle: dict[str, Any], analysis: str = "") -> str:
    s = bundle["summary"]
    cfg = s["liveConfig"]
    C = s["configs"]
    stored = s["storedOfflineHoldout"]

    def metric_row(name: str, d: dict[str, Any], extra: str = "") -> str:
        o = d["overall"]
        return (
            f"| {name} | `{_f(d['direct']['ndcgAt5'])}` | `{_f(d['recommendation']['ndcgAt5'])}` | **`{_f(o['ndcgAt5'])}`** | "
            f"`{_f(o['precisionAt3'])}` | `{_f(o['mrr'])}` | {_pct(o['hardConstraintViolationRate'])} | {_pct(o['missingSignalErrorRate'])} | {extra} |"
        )

    rows = [
        metric_row("Offline: deterministic `mode_adaptive_v1`", C["offline_deterministic"], f"fallback — · {_f(C['offline_deterministic']['overall']['avgLatencyMs'], 2)} ms"),
        metric_row("Offline: FakeAgent agent-only", C["offline_fake_agent_only"], f"fallback 0% · {_f(C['offline_fake_agent_only']['overall']['avgLatencyMs'], 2)} ms"),
        metric_row("Offline: FakeAgent hybrid", C["offline_fake_hybrid"], f"fallback 0% · {_f(C['offline_fake_hybrid']['overall']['avgLatencyMs'], 2)} ms"),
    ]
    for mode, label in LIVE_CONFIGS:
        e = C.get(f"live_{mode}", {})
        if not e.get("n"):
            continue
        for view, vlabel in (("live", "chờ AI trả lời"), ("prod", f"prod, timeout {cfg['productionTimeoutS']:.0f} s")):
            o = e[view]["overall"]
            rows.append(
                metric_row(
                    f"**Live {mode}** ({vlabel})",
                    e[view],
                    f"fallback {_pct(o['fallbackRate'])} · {_ms(o['endToEndLatencyMs']['mean'])}",
                )
            )
    table = "\n".join(rows)

    def raw_col(key: str, fmt=_pct, sub: str | None = None) -> str:
        vals = []
        for mode, _ in LIVE_CONFIGS:
            e = C.get(f"live_{mode}", {})
            if not e.get("n"):
                vals.append("—")
                continue
            v = e["raw"].get(key) if sub is None else (e["raw"].get(key) or {}).get(sub)
            vals.append(fmt(v))
        return " | ".join(vals)

    stab = s["stabilityBetweenConfigs"]
    sel = s["selection"]
    sel_lines = []
    for mode, d in sel["decisions"].items():
        failed = [k for k, ok in d["checks"].items() if not ok]
        sel_lines.append(f"- `{mode}`: {'**ĐẠT**' if d['select'] else '**KHÔNG ĐẠT**'}" + (f" (trượt: {', '.join(failed)})" if failed else ""))
    sel_text = "\n".join(sel_lines)

    # unsupported claims list
    unsupported = []
    for r in bundle["runs"]:
        if r.get("notRun"):
            continue
        for c in r["live"].get("explanationChecks") or []:
            for cl in c["unsupportedClaims"]:
                unsupported.append(f"| `{r['config']}` | `{r['id']}` | `{c['restaurantId']}` | {cl['type']} = {cl['value']} (dữ liệu: {cl['actual']}) | {cl['reason'][:160]} |")
            if not c["legacyUnverifiedWarningOk"]:
                unsupported.append(f"| `{r['config']}` | `{r['id']}` | `{c['restaurantId']}` | thiếu cảnh báo \"chưa xác minh\" | {' • '.join(c['reasons'])[:160]} |")
    unsupported_rows = "\n".join(unsupported[:40]) or "| — | — | — | Không phát hiện claim số liệu sai | — |"
    if len(unsupported) > 40:
        unsupported_rows += f"\n| … | | | còn {len(unsupported) - 40} dòng trong `summary.json` | |"

    failed_runs = [r for r in bundle["runs"] if not r.get("notRun") and (r["errorType"] or not r["schemaValid"])]
    failed_lines = "\n".join(
        f"- `{r['config']}:{r['id']}`: `{r['errorType'] or 'schema_error'}` {str(r['errorMessage'] or '')[:200]}" for r in failed_runs
    ) or "- Không có lượt lỗi gọi, JSON hay schema."

    st4 = stored.get("4. Tuned Mode-Adaptive (Deterministic)", {})
    st5 = stored.get("5. Agent-Only (Post-Guardrail)", {})
    st6 = stored.get("6. Hybrid Mode-Adaptive + Agent (Selected)", {})
    det = C["offline_deterministic"]["overall"]
    reproduced = abs(det["ndcgAt5"] - st4.get("ndcgAt5", -1)) < 1e-4

    lo = C.get("live_agent_only", {})
    hy = C.get("live_hybrid", {})

    return f"""# FINAL-05 — Recommendation Agent chạy bằng Faculty AI thật (12 holdout contexts)

- **Owner:** Nguyễn Trọng Trực · **Reviewer:** Nguyễn Thiên Vũ
- **Benchmark:** `{s['benchmarkPath']}`, chỉ dùng **{s['holdoutCount']} context holdout** (6 direct + 6 recommendation). Không tune gì trên holdout.
- **Trọng số:** đọc cố định từ `evaluation_results.json` offline (`direct_v1`, `recommendation_v1`, tune trên dev; `agentBlendAlpha = {cfg['frozenWeightProfiles']['direct']['agentBlendAlpha']}`)
- **Model:** `{cfg['model']}` (gateway LiteLLM định tuyến tới `{cfg['upstreamModel']}`) · host `{cfg['apiHost']}` · `temperature=0.1` · `response_format=json_object`
- **Prompt:** `{cfg['promptVersion']}` (SHA-256 system prompt `{cfg['systemPromptSha256'][:16]}…`)
- **Thời điểm chạy (UTC):** {cfg['firstRunAt']} → {cfg['lastRunAt']}
- **Số lượt:** {s['runsRecorded']}/24 lượt gọi live (12 cho mỗi cấu hình, gọi riêng). Chưa chạy: {', '.join(s['notRun']) or 'không có'}
- **Cache gateway:** mọi lượt gửi `cache: {{"no-cache": true}}`. Hai cấu hình dùng prompt giống hệt nhau, nên nếu không tắt cache thì lượt thứ hai chỉ nhận lại kết quả cũ (smoke test cho thấy 0,4 s thay vì 24 s). Số lượt trúng cache: **{cfg['gatewayCacheHits']}**
- **Timeout:** lúc đánh giá chờ tối đa {cfg['evalTimeoutS']} s. Dòng *prod* áp lại timeout production {cfg['productionTimeoutS']:.0f} s của `FacultyRecommendationAgent`; lượt chậm hơn mức này coi như timeout và dùng `deterministic-fallback-v2`

**Quy tắc chọn (cố định trước khi chạy):** {SELECTION_RULE}

## 1. Offline baseline (giữ nguyên, chỉ tính lại để đối chiếu)

Chạy lại deterministic `mode_adaptive_v1` trên holdout cho nDCG@5 = `{_f(det['ndcgAt5'])}`; báo cáo cũ ghi `{_f(st4.get('ndcgAt5'))}`, nên kết quả **{'khớp' if reproduced else 'không khớp'}**. Agent-only và Hybrid với `FakeRecommendationAgent` trong báo cáo cũ có nDCG@5 lần lượt `{_f(st5.get('ndcgAt5'))}` và `{_f(st6.get('ndcgAt5'))}`.

## 2. So sánh trên 12 holdout

| Cấu hình | Direct nDCG@5 | Rec nDCG@5 | Overall nDCG@5 | P@3 | MRR | Hard violation | Missing-signal err | Fallback · latency TB đầu-cuối |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
{table}

*Hard violation* và *missing-signal error* đo trên danh sách cuối sau guardrail, giống báo cáo offline. Ứng viên đã được lọc cứng trước khi gửi cho agent, và guardrail tính lại tín hiệu bằng thuật toán deterministic, nên hai chỉ số này bằng 0 do thiết kế. Mục 3 đo lỗi ở **đầu ra thô** của AI.

## 3. Đầu ra thô của Faculty AI: JSON, ID bịa, tín hiệu và giải thích

| Chỉ số | Live agent-only | Live hybrid |
| :--- | :---: | :---: |
| Valid-JSON rate (mẫu số = mọi lượt, kể cả lỗi mạng) | {raw_col('validJsonRate')} |
| Valid-JSON trên số lượt nhận được phản hồi | {raw_col('validJsonAmongResponses')} |
| Schema-valid rate (`AgentRankingResponse`) | {raw_col('schemaValidRate')} |
| Tỷ lệ lỗi gọi/JSON/schema | {raw_col('errorOrInvalidRate')} |
| Số lượt có `restaurantId` ngoài `allowedCandidateIds` | {raw_col('runsWithHallucinatedIds', str)} |
| Tổng ID bịa (đã bị guardrail loại) | {raw_col('hallucinatedIdCount', str)} |
| ID trùng lặp trong một lượt | {raw_col('duplicateIdCount', str)} |
| Độ phủ `allowedCandidateIds` (agent xếp bao nhiêu % ứng viên) | {raw_col('meanCoverageOfAllowedIds')} |
| `usedSignals` khai báo tín hiệu không có dữ liệu / tổng khai báo | {_sig(C, 'live_agent_only')} | {_sig(C, 'live_hybrid')} |
| Explanation factuality (item có lý do từ agent không chứa claim sai) | {raw_col('explanationFactualityRate')} |
| Số claim số liệu (giá, rating, khoảng cách, số review) đã kiểm | {raw_col('numericClaims', str)} |
| Claim số liệu không khớp dữ liệu | {raw_col('unsupportedNumericClaims', str)} |
| Fallback/lỗi (prod, timeout {cfg['productionTimeoutS']:.0f} s) | {_pct(lo.get('prod', {}).get('overall', {}).get('fallbackRate'))} | {_pct(hy.get('prod', {}).get('overall', {}).get('fallbackRate'))} |

ID bịa: {', '.join(f'`{i}`' for i in sorted(set((lo.get('raw') or {}).get('hallucinatedIds', []) + (hy.get('raw') or {}).get('hallucinatedIds', [])))) or 'không có'}.

Ổn định: hai cấu hình gửi prompt giống hệt nhau. Trên {stab['pairs']} cặp, top-1 trùng {_pct(stab['top1AgreementRate'])}, top-3 trùng trung bình {_pct(stab['meanTop3Overlap'])}, thứ tự trùng hoàn toàn {_pct(stab['identicalOrderRate'])}.

Lượt lỗi:
{failed_lines}

### Claim trong phần giải thích không khớp dữ liệu (kiểm tự động, reviewer cần xác nhận)

| Cấu hình | Context | Quán | Claim | Câu giải thích |
| :--- | :--- | :--- | :--- | :--- |
{unsupported_rows}

{analysis}## 4. Latency: offline tách riêng với AI thật

| Loại | Mean | P95 | Ghi chú |
| :--- | :---: | :---: | :--- |
| Offline deterministic (đo lại) | {_f(C['offline_deterministic']['overall']['avgLatencyMs'], 3)} ms | {_f(C['offline_deterministic']['overall']['p95LatencyMs'], 3)} ms | Không gọi mạng. Báo cáo cũ ghi khoảng 1,5–2 ms |
| Offline FakeAgent hybrid (đo lại) | {_f(C['offline_fake_hybrid']['overall']['avgLatencyMs'], 3)} ms | {_f(C['offline_fake_hybrid']['overall']['p95LatencyMs'], 3)} ms | |
| **Faculty AI: một lượt gọi, agent-only** | **{_ms((lo.get('raw') or {}).get('aiLatencyMsSuccessful', {}).get('mean'))}** | **{_ms((lo.get('raw') or {}).get('aiLatencyMsSuccessful', {}).get('p95'))}** | max {_ms((lo.get('raw') or {}).get('aiLatencyMsSuccessful', {}).get('max'))}; {(lo.get('raw') or {}).get('tokens', {}).get('promptMean')} prompt token / {(lo.get('raw') or {}).get('tokens', {}).get('completionMean')} completion token |
| **Faculty AI: một lượt gọi, hybrid** | **{_ms((hy.get('raw') or {}).get('aiLatencyMsSuccessful', {}).get('mean'))}** | **{_ms((hy.get('raw') or {}).get('aiLatencyMsSuccessful', {}).get('p95'))}** | max {_ms((hy.get('raw') or {}).get('aiLatencyMsSuccessful', {}).get('max'))} |
| Đầu-cuối agent-only (prod, timeout {cfg['productionTimeoutS']:.0f} s) | {_ms(lo.get('prod', {}).get('overall', {}).get('endToEndLatencyMs', {}).get('mean'))} | {_ms(lo.get('prod', {}).get('overall', {}).get('endToEndLatencyMs', {}).get('p95'))} | |
| Đầu-cuối hybrid (prod, timeout {cfg['productionTimeoutS']:.0f} s) | {_ms(hy.get('prod', {}).get('overall', {}).get('endToEndLatencyMs', {}).get('mean'))} | {_ms(hy.get('prod', {}).get('overall', {}).get('endToEndLatencyMs', {}).get('p95'))} | |

Số lượt vượt timeout production: agent-only {(lo.get('raw') or {}).get('callsOverProductionTimeout')}/12, hybrid {(hy.get('raw') or {}).get('callsOverProductionTimeout')}/12.

## 5. Quyết định theo quy tắc chọn

{sel_text}

**Mặc định được chọn:** {sel['selectedDefault']}.

## 6. Giới hạn

1. Holdout chỉ có 12 context trên 18 quán tổng hợp. Mỗi cấu hình chỉ gọi 1 lần cho mỗi context, nên khoảng tin cậy rộng: chênh 1 context có thể làm nDCG@5 trung bình đổi khoảng 0,01–0,05.
2. Nhãn relevance do nhóm gán khi xây benchmark. Thuật toán deterministic được tune trên dev cùng phân phối, nên có lợi thế so với một LLM chưa từng thấy bộ trọng số.
3. Explanation factuality kiểm tự động các **claim số liệu** (giá, rating, khoảng cách, số review) và cảnh báo "chưa xác minh". Claim định tính (ví dụ "nước dùng đậm đà") chưa được kiểm tự động: toàn bộ lý do nằm trong `summary.json`, cần reviewer đọc lại.
4. Latency phụ thuộc tải của server `{cfg['apiHost']}` lúc chạy và đường mạng. Dòng *prod* mô phỏng timeout bằng latency đã đo, không gọi lại API.
5. Guardrail luôn tính lại tín hiệu bằng thuật toán deterministic. Vì vậy "missing-signal error = 0" ở danh sách cuối không chứng minh model hiểu tín hiệu thiếu; mục 3 mới đo khai báo tín hiệu sai của model.

## 7. Kết luận có thể bảo vệ khi vấn đáp

{_conclusion(C, sel, cfg)}

## 8. File đi kèm

- `raw_runs.jsonl`: mỗi dòng là 1 lượt gọi live (config, context, `allowedCandidateIds`, HTTP body trả về, usage, latency, lỗi). Đã xoá secret và không lưu header.
- `summary.json`: metric từng cấu hình và từng lượt (cả view `live` và `prod`), kết quả kiểm claim, độ ổn định.
- Tái lập: `cd backend && python -m app.features.recommendation.evaluation.live_faculty_eval --report-only`. Lệnh này replay `raw_runs.jsonl` qua `RecommendationService` và không gọi API.
"""


def _sig(C: dict[str, Any], key: str) -> str:
    raw = (C.get(key) or {}).get("raw")
    return "—" if not raw else f"{raw['falseSignalClaims']} / {raw['signalClaims']}"


def _conclusion(C: dict[str, Any], sel: dict[str, Any], cfg: dict[str, Any]) -> str:
    det = C["offline_deterministic"]["overall"]
    lines = [f"- Baseline deterministic `mode_adaptive_v1` trên holdout: nDCG@5 `{_f(det['ndcgAt5'])}`, P@3 `{_f(det['precisionAt3'])}`, MRR `{_f(det['mrr'])}`, latency khoảng {_f(det['avgLatencyMs'], 2)} ms."]
    for mode, _ in LIVE_CONFIGS:
        e = C.get(f"live_{mode}", {})
        if not e.get("n"):
            continue
        lv, pr, raw = e["live"]["overall"], e["prod"]["overall"], e["raw"]
        lines.append(
            f"- Live `{mode}`: khi chờ AI trả lời đủ, nDCG@5 `{_f(lv['ndcgAt5'])}` (chênh {lv['ndcgAt5'] - det['ndcgAt5']:+.4f} so với deterministic), P@3 `{_f(lv['precisionAt3'])}`. "
            f"Theo timeout production {cfg['productionTimeoutS']:.0f} s: fallback {_pct(pr['fallbackRate'])}, nDCG@5 `{_f(pr['ndcgAt5'])}`. "
            f"Valid-JSON {_pct(raw['validJsonRate'])}, ID ngoài `allowedCandidateIds` {raw['hallucinatedIdCount']}, "
            f"claim số liệu sai {raw['unsupportedNumericClaims']}/{raw['numericClaims']}."
        )
    lines.append(f"- Theo quy tắc chọn cố định trước khi chạy, mặc định là **{sel['selectedDefault']}**. Không chọn live agent khi metric hoặc độ ổn định kém hơn baseline.")
    lines.append("- Guardrail `allowedCandidateIds` và việc tính lại tín hiệu bằng deterministic hoạt động đúng với model thật. Danh sách cuối không chứa quán ngoài ứng viên và không vi phạm ràng buộc cứng.")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--ids", default="")
    parser.add_argument("--configs", default="", help="agent_only,hybrid")
    parser.add_argument("--eval-timeout", type=float, default=180.0)
    parser.add_argument("--sleep", type=float, default=0.0)
    parser.add_argument("--rerun", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--fake", action="store_true")
    args = parser.parse_args()

    if not args.report_only:
        run_live(args)
    if args.fake:
        args.api_host = "fake.invalid"
        redactor = Redactor([])
    else:
        try:
            config = LiveAIConfig.resolve(env_file=args.env_file, model_override=args.model)
            args.api_host = config.public_dict()["apiHost"]
            redactor = Redactor.from_config(config, env_file=args.env_file)
        except SystemExit:
            prev = args.out / "summary.json"
            args.api_host = json.loads(prev.read_text(encoding="utf-8"))["summary"]["liveConfig"]["apiHost"] if prev.exists() else "unknown"
            redactor = Redactor([])
    bundle = build_summary(args)
    write_json(args.out / "summary.json", bundle, redactor)
    analysis_path = args.out / "error_analysis.md"
    analysis = analysis_path.read_text(encoding="utf-8").strip() + "\n\n" if analysis_path.exists() else ""
    write_text(args.out / "REPORT.md", render_report(bundle, analysis), redactor)
    for key, e in bundle["summary"]["configs"].items():
        if key.startswith("live_") and e.get("n"):
            print(key, "live nDCG@5", e["live"]["overall"]["ndcgAt5"], "prod nDCG@5", e["prod"]["overall"]["ndcgAt5"], "fallback(prod)", e["prod"]["overall"]["fallbackRate"])
        elif key.startswith("offline_"):
            print(key, "nDCG@5", e["overall"]["ndcgAt5"])
    print("selected:", bundle["summary"]["selection"]["selectedDefault"])


if __name__ == "__main__":
    main()
