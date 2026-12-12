"""FINAL-05 improvement round (v3): AI re-ranks only the deterministic top-8, live Faculty AI.

Usage (from ``backend/``)::

    python -m app.features.recommendation.evaluation.live_faculty_eval_v3 --env-file /path/.env --split dev --limit 1  # smoke
    python -m app.features.recommendation.evaluation.live_faculty_eval_v3 --env-file /path/.env --split dev
    python -m app.features.recommendation.evaluation.live_faculty_eval_v3 --env-file /path/.env --split test   # holdout, once
    python -m app.features.recommendation.evaluation.live_faculty_eval_v3 --report-only

Nothing is tuned: weight profiles are the frozen dev-tuned ones, ``alpha`` is the frozen
``agentBlendAlpha`` (0.25), K=8 / N=5 / prompt ``final05-rerank-v3`` are fixed in ``rerank.py`` before
any live call. The dev split is run first as a sanity check; the holdout is run once.
"""

from __future__ import annotations

import argparse
import json
import math
import random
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
from app.data.contracts import SearchContext
from app.data.database import connect_database, initialize_database
from app.features.recommendation.agent import RecommendationAgentError
from app.features.recommendation.evaluation.dataset_builder import BENCHMARK_JSON_PATH, seed_evaluation_database
from app.features.recommendation.evaluation.evaluate_weights import (
    check_item_violations,
    ndcg_at_k,
    precision_at_k,
    reciprocal_rank,
)
from app.features.recommendation.evaluation.live_faculty_eval import (
    DEFAULT_OUT_DIR as V2_OUT_DIR,
    load_frozen_profiles,
)
from app.features.recommendation.explanation_guard import fact_check_reasons
from app.features.recommendation.rerank import (
    RERANK_MAX_TOKENS,
    RERANK_PROMPT_VERSION,
    RERANK_SYSTEM_PROMPT,
    RERANK_TOP_K,
    RERANK_TOP_N,
    FacultyRerankAgent,
    RerankResponse,
    apply_rerank,
    should_rerank,
)
from app.features.recommendation.service import RecommendationService


BACKEND_ROOT = Path(__file__).resolve().parents[4]
REPO_ROOT = BACKEND_ROOT.parent
DEFAULT_OUT_DIR = V2_OUT_DIR.parent / "live-faculty-ai-v3"
CONFIGS = ("agent_only", "hybrid")
SYNC_BUDGET_S = 10.0  # old synchronous production timeout
ASYNC_BUDGET_S = 20.0  # FacultyRerankAgent timeout for the background refinement
SELECTION_RULE = (
    "Cố định trước khi chạy. Trên 12 holdout, một cấu hình v3 được BẬT làm refinement bất đồng bộ khi: "
    "(1) nDCG@5 ≥ deterministic, (2) P@3 ≥ deterministic, (3) không có vi phạm ràng buộc cứng và không có ID ngoài top-8 "
    "trong danh sách cuối, (4) fallback/lỗi ≤ 10 % với ngân sách 20 s, (5) P95 latency AI ≤ 20 s. "
    "Được dùng ĐỒNG BỘ (thay deterministic trong response đầu) chỉ khi thêm P95 ≤ 10 s và fallback ≤ 10 % với 10 s. "
    "Nếu (1)–(5) đạt nhưng ΔnDCG@5 không có ý nghĩa thống kê (khoảng tin cậy bootstrap 95 % chứa 0), "
    "ghi rõ là 'không kém hơn', không nói là 'tốt hơn'."
)


def _cases(split: str) -> list[dict[str, Any]]:
    cases = json.loads(BENCHMARK_JSON_PATH.read_text(encoding="utf-8"))
    return [c for c in cases if c["split"] == split]


def _det_service(conn, profile) -> RecommendationService:
    return RecommendationService(connection=conn, custom_weight_profile=profile, scoring_mode="deterministic", persist_runs=False)


def _fake_responder(body: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(body["messages"][-1]["content"])
    ids = [c["id"] for c in payload["candidates"]]
    return {"order": ids[:RERANK_TOP_N][::-1], "why": {i: "Phù hợp tiêu chí (fake)." for i in ids[:RERANK_TOP_N]}}


def run_live(args: argparse.Namespace) -> None:
    raw_path: Path = args.out / "raw_runs.jsonl"
    if args.rerun and raw_path.exists():
        raw_path.unlink()
    done = {(r["split"], r["config"], r["id"]) for r in read_jsonl(raw_path)}
    if args.fake:
        config = LiveAIConfig(base_url="https://fake.invalid/v1", api_key="fake-key-not-secret", model="fake-transport")
        inner: httpx.BaseTransport = make_fake_transport(_fake_responder)
    else:
        config = LiveAIConfig.resolve(env_file=args.env_file, model_override=args.model)
        inner = default_transport()
    redactor = Redactor.from_config(config, env_file=args.env_file)
    profiles = load_frozen_profiles()
    cases = _cases(args.split)
    if args.limit:
        cases = cases[: args.limit]

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "v3.db"
        initialize_database(db)
        conn = connect_database(db)
        try:
            seed_evaluation_database(conn)
            for case in cases:
                ctx = SearchContext.model_validate(case["searchContext"])
                svc = _det_service(conn, profiles[ctx.mode.value])
                det = svc.recommend_with_metadata(ctx)
                items = list(det.items)
                tags = svc._fetch_candidate_bundle(ctx)[0].tags_by_restaurant_id  # noqa: SLF001
                for cfg in CONFIGS:
                    if (args.split, cfg, case["id"]) in done:
                        continue
                    base = {
                        "split": args.split,
                        "config": cfg,
                        "id": case["id"],
                        "mode": case["mode"],
                        "model": config.model,
                        "promptVersion": RERANK_PROMPT_VERSION,
                        "topK": RERANK_TOP_K,
                        "topN": RERANK_TOP_N,
                        "maxTokens": RERANK_MAX_TOKENS,
                        "evalTimeoutS": args.eval_timeout,
                        "detIds": [it.restaurant.id for it in items],
                        "sentIds": [it.restaurant.id for it in items[:RERANK_TOP_K]],
                    }
                    if not should_rerank(ctx, items):
                        append_jsonl(raw_path, {**base, "skipped": True, "ranAt": utc_now()}, redactor)
                        print(f"[{args.split}:{cfg}:{case['id']}] skipped (<2 candidates)", flush=True)
                        continue
                    transport = RecordingTransport(inner)
                    client = httpx.Client(transport=transport, timeout=args.eval_timeout)
                    agent = FacultyRerankAgent(api_base_url=config.base_url, api_key=config.api_key, model_name=config.model, http_client=client)
                    err = None
                    try:
                        agent.rerank(ctx, items[:RERANK_TOP_K], tags_by_restaurant_id=tags)
                    except RecommendationAgentError as exc:
                        err = str(exc)
                    finally:
                        client.close()
                    call = transport.calls[-1] if transport.calls else None
                    info = classify_completion(call)
                    append_jsonl(
                        raw_path,
                        {**base, "skipped": False, "ranAt": call.started_at if call else utc_now(), "agentError": err, **info},
                        redactor,
                    )
                    print(f"[{args.split}:{cfg}:{case['id']}] {info['errorType'] or 'ok'} {info['aiLatencyMs']} ms", flush=True)
        finally:
            conn.close()


def _score(ids: list[str], items, ctx, rel) -> dict[str, Any]:
    hard = miss = 0
    for it in items:
        hv, me, _ = check_item_violations(it, ctx)
        hard += hv
        miss += me
    return {
        "rankedIds": ids,
        "ndcgAt5": round(ndcg_at_k(ids, rel, k=5), 4),
        "precisionAt3": round(precision_at_k(ids, rel, k=3), 4),
        "rr": round(reciprocal_rank(ids, rel), 4),
        "items": len(items),
        "hardViolations": hard,
        "missingSignalErrors": miss,
    }


def paired_stats(deltas: list[float], *, seed: int = 20261212, n_boot: int = 10000) -> dict[str, Any]:
    """Wins/ties/losses, exact two-sided sign test and percentile bootstrap CI of the mean delta."""

    n = len(deltas)
    if n == 0:
        return {"n": 0}
    wins = sum(d > 1e-9 for d in deltas)
    losses = sum(d < -1e-9 for d in deltas)
    ties = n - wins - losses
    m = wins + losses
    if m:
        k = min(wins, losses)
        p = min(1.0, 2 * sum(math.comb(m, i) for i in range(k + 1)) / 2**m)
    else:
        p = 1.0
    rng = random.Random(seed)
    boots = sorted(sum(rng.choice(deltas) for _ in range(n)) / n for _ in range(n_boot))
    lo, hi = boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]
    return {
        "n": n,
        "meanDelta": round(sum(deltas) / n, 4),
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "signTestP": round(p, 4),
        "bootstrapCI95": [round(lo, 4), round(hi, 4)],
        "significant": lo > 0 or hi < 0,
    }


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    records = read_jsonl(args.out / "raw_runs.jsonl")
    idx = {(r["split"], r["config"], r["id"]): r for r in records}
    profiles = load_frozen_profiles()
    results: dict[str, Any] = {}
    runs_out: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "v3r.db"
        initialize_database(db)
        conn = connect_database(db)
        try:
            seed_evaluation_database(conn)
            for split in ("dev", "test"):
                cases = _cases(split)
                if not any(k[0] == split for k in idx):
                    continue
                det_rows = []
                per_cfg: dict[str, list[dict[str, Any]]] = {c: [] for c in CONFIGS}
                for case in cases:
                    ctx = SearchContext.model_validate(case["searchContext"])
                    rel = case["relevance"]
                    profile = profiles[ctx.mode.value]
                    svc = _det_service(conn, profile)
                    t0 = time.perf_counter()
                    det = svc.recommend_with_metadata(ctx)
                    det_ms = (time.perf_counter() - t0) * 1000.0
                    items = list(det.items)
                    det_ids = [it.restaurant.id for it in items]
                    det_rows.append({"id": case["id"], "mode": case["mode"], **_score(det_ids, items, ctx, rel), "latencyMs": round(det_ms, 3)})
                    for cfg in CONFIGS:
                        rec = idx.get((split, cfg, case["id"]))
                        if rec is None:
                            continue
                        row: dict[str, Any] = {"split": split, "config": cfg, "id": case["id"], "mode": case["mode"], "skipped": rec.get("skipped", False)}
                        resp = None
                        raw_ids: list[str] = []
                        outside: list[str] = []
                        claims: list[dict[str, Any]] = []
                        if not row["skipped"] and rec.get("errorType") is None:
                            try:
                                resp = RerankResponse.model_validate(rec["parsedJson"])
                            except Exception:  # noqa: BLE001
                                resp = None
                            if resp is not None:
                                sent = set(rec["sentIds"])
                                raw_ids = [i for i in resp.order if i in sent]
                                outside = [i for i in resp.order if i not in sent]
                                cand = {it.restaurant.id: it.restaurant for it in items}
                                for rid, why in (resp.why or {}).items():
                                    if rid in cand:
                                        for cl in fact_check_reasons([why], cand[rid], ctx):
                                            claims.append({**cl, "restaurantId": rid})
                        latency = rec.get("aiLatencyMs") or 0.0
                        row.update(
                            {
                                "errorType": rec.get("errorType"),
                                "errorMessage": rec.get("errorMessage"),
                                "aiLatencyMs": rec.get("aiLatencyMs"),
                                "usage": rec.get("usage"),
                                "finishReason": rec.get("finishReason"),
                                "cacheHit": rec.get("cacheHit"),
                                "validJson": (not row["skipped"]) and rec.get("errorType") is None,
                                "schemaValid": resp is not None,
                                "rawOrder": (resp.order if resp else []),
                                "idsOutsideTopK": outside,
                                "why": (resp.why if resp else {}),
                                "numericClaims": claims,
                            }
                        )
                        for view, budget in (("live", None), ("async20", ASYNC_BUDGET_S), ("sync10", SYNC_BUDGET_S)):
                            ok = resp is not None and (budget is None or latency <= budget * 1000)
                            if ok:
                                outc = apply_rerank(items, resp, ctx, scoring_mode=cfg, alpha=profile.agent_blend_alpha)
                                fitems = outc.items
                                extra = {
                                    "explanationsUsed": outc.explanations_used,
                                    "explanationsRejected": outc.explanations_rejected,
                                    "fallback": False,
                                }
                            else:
                                fitems = items
                                extra = {"explanationsUsed": 0, "explanationsRejected": [], "fallback": not row["skipped"]}
                            ids = [it.restaurant.id for it in fitems]
                            row[view] = {
                                **_score(ids, fitems, ctx, rel),
                                **extra,
                                "idsNotInCandidates": [i for i in ids if i not in det_ids],
                            }
                        row["rawNdcgAgentOrder"] = round(ndcg_at_k(raw_ids + [i for i in det_ids if i not in raw_ids], rel, k=5), 4) if resp else None
                        per_cfg[cfg].append(row)
                        runs_out.append(row)

                def agg(rows: list[dict[str, Any]], view: str | None) -> dict[str, Any]:
                    def g(r):
                        return r if view is None else r[view]

                    out: dict[str, Any] = {}
                    for grp in ("direct", "recommendation", "overall"):
                        rs = [g(r) for r in rows if grp == "overall" or r["mode"] == grp]
                        out[grp] = {
                            "count": len(rs),
                            "ndcgAt5": round(sum(x["ndcgAt5"] for x in rs) / max(1, len(rs)), 4),
                            "precisionAt3": round(sum(x["precisionAt3"] for x in rs) / max(1, len(rs)), 4),
                            "mrr": round(sum(x["rr"] for x in rs) / max(1, len(rs)), 4),
                        }
                    tot = sum(g(r)["items"] for r in rows)
                    out["overall"]["hardConstraintViolationRate"] = round(sum(g(r)["hardViolations"] for r in rows) / max(1, tot), 4)
                    out["overall"]["missingSignalErrorRate"] = round(sum(g(r)["missingSignalErrors"] for r in rows) / max(1, tot), 4)
                    if view is not None:
                        called = [r for r in rows if not r["skipped"]]
                        out["overall"]["fallbackRate"] = round(sum(r[view]["fallback"] for r in called) / max(1, len(called)), 4)
                        out["overall"]["idsNotInCandidates"] = sum(len(r[view]["idsNotInCandidates"]) for r in rows)
                    return out

                det_by = {r["id"]: r for r in det_rows}
                sres: dict[str, Any] = {"deterministic": agg(det_rows, None)}
                sres["deterministic"]["overall"]["avgLatencyMs"] = round(sum(r["latencyMs"] for r in det_rows) / len(det_rows), 3)
                sres["deterministic"]["overall"]["p95LatencyMs"] = p95([r["latencyMs"] for r in det_rows])
                for cfg, rows in per_cfg.items():
                    if not rows:
                        continue
                    called = [r for r in rows if not r["skipped"]]
                    lat = [r["aiLatencyMs"] for r in called if r["aiLatencyMs"] is not None]
                    all_claims = [c for r in called for c in r["numericClaims"]]
                    entry: dict[str, Any] = {view: agg(rows, view) for view in ("live", "async20", "sync10")}
                    entry["raw"] = {
                        "runs": len(rows),
                        "calls": len(called),
                        "skippedSingleCandidate": len(rows) - len(called),
                        "validJsonRate": round(sum(r["validJson"] for r in called) / max(1, len(called)), 4),
                        "schemaValidRate": round(sum(r["schemaValid"] for r in called) / max(1, len(called)), 4),
                        "errors": {
                            k: sum(1 for r in called if (r["errorType"] or ("schema_error" if not r["schemaValid"] else None)) == k)
                            for k in {r["errorType"] or "schema_error" for r in called if r["errorType"] or not r["schemaValid"]}
                        },
                        "runsWithIdsOutsideTopK": sum(bool(r["idsOutsideTopK"]) for r in called),
                        "idsOutsideTopK": sorted({i for r in called for i in r["idsOutsideTopK"]}),
                        "numericClaims": len(all_claims),
                        "unsupportedNumericClaims": [c for c in all_claims if not c["supported"]],
                        "explanationsUsedLive": sum(r["live"]["explanationsUsed"] for r in called),
                        "explanationsRejectedLive": sum(len(r["live"]["explanationsRejected"]) for r in called),
                        "aiLatencyMs": {"mean": mean(lat), "p95": p95(lat), "max": max(lat) if lat else None},
                        "tokens": {
                            "promptMean": mean([(r["usage"] or {}).get("prompt_tokens", 0) for r in called if r["usage"]]),
                            "completionMean": mean([(r["usage"] or {}).get("completion_tokens", 0) for r in called if r["usage"]]),
                        },
                        "overSync10": sum(v > SYNC_BUDGET_S * 1000 for v in lat),
                        "overAsync20": sum(v > ASYNC_BUDGET_S * 1000 for v in lat),
                        "cacheHits": sum(bool(r["cacheHit"]) for r in called),
                    }
                    entry["pairedVsDeterministic"] = {
                        view: paired_stats([r[view]["ndcgAt5"] - det_by[r["id"]]["ndcgAt5"] for r in rows]) for view in ("live", "async20")
                    }
                    sres[cfg] = entry
                # stability between the two configs (identical prompts)
                pairs = []
                for case in cases:
                    a = idx.get((split, "agent_only", case["id"]))
                    b = idx.get((split, "hybrid", case["id"]))
                    if a and b and a.get("parsedJson") and b.get("parsedJson"):
                        oa, ob = a["parsedJson"].get("order", []), b["parsedJson"].get("order", [])
                        pairs.append({"id": case["id"], "top1Same": bool(oa and ob and oa[0] == ob[0]), "sameOrder": oa == ob})
                sres["stability"] = {
                    "pairs": len(pairs),
                    "top1AgreementRate": round(sum(p["top1Same"] for p in pairs) / max(1, len(pairs)), 4) if pairs else None,
                    "identicalOrderRate": round(sum(p["sameOrder"] for p in pairs) / max(1, len(pairs)), 4) if pairs else None,
                }
                results[split] = sres
        finally:
            conn.close()

    # previous live round (v2, full ranking) for the statistical note
    prev = {}
    prev_path = V2_OUT_DIR / "summary.json"
    if prev_path.exists():
        pb = json.loads(prev_path.read_text(encoding="utf-8"))
        det_prev = {r["id"]: r["ndcgAt5"] for r in pb["offlineRuns"]["deterministic"]}
        for cfg in CONFIGS:
            rows = [r for r in pb["runs"] if r["config"] == cfg and not r.get("notRun")]
            prev[cfg] = {
                view: paired_stats([r[view]["ndcgAt5"] - det_prev[r["id"]] for r in rows]) for view in ("live", "prod")
            }
            prev[cfg]["aiLatencyMs"] = pb["summary"]["configs"][f"live_{cfg}"]["raw"]["aiLatencyMsSuccessful"]
            prev[cfg]["completionTokensMean"] = pb["summary"]["configs"][f"live_{cfg}"]["raw"]["tokens"]["completionMean"]
            prev[cfg]["liveNdcg"] = pb["summary"]["configs"][f"live_{cfg}"]["live"]["overall"]["ndcgAt5"]
            prev[cfg]["prodFallback"] = pb["summary"]["configs"][f"live_{cfg}"]["prod"]["overall"]["fallbackRate"]

    selection: dict[str, Any] = {"rule": SELECTION_RULE, "decisions": {}}
    test = results.get("test")
    if test:
        det = test["deterministic"]["overall"]
        for cfg in CONFIGS:
            e = test.get(cfg)
            if not e:
                continue
            a20 = e["async20"]["overall"]
            s10 = e["sync10"]["overall"]
            checks = {
                "ndcgAt5>=deterministic": a20["ndcgAt5"] >= det["ndcgAt5"],
                "precisionAt3>=deterministic": a20["precisionAt3"] >= det["precisionAt3"],
                "noViolationNoOutsideId": a20["hardConstraintViolationRate"] == 0 and a20["idsNotInCandidates"] == 0,
                "fallback<=10%@20s": a20["fallbackRate"] <= 0.10,
                "p95<=20s": (e["raw"]["aiLatencyMs"]["p95"] or 1e9) <= ASYNC_BUDGET_S * 1000,
            }
            sync_ok = all(checks.values()) and (e["raw"]["aiLatencyMs"]["p95"] or 1e9) <= SYNC_BUDGET_S * 1000 and s10["fallbackRate"] <= 0.10
            selection["decisions"][cfg] = {
                "checks": checks,
                "enableAsync": all(checks.values()),
                "enableSync": sync_ok,
                "significant": e["pairedVsDeterministic"]["async20"]["significant"],
            }
    summary = {
        "task": "FINAL-05 improvement round (v3 rerank top-K) — live Faculty AI",
        "generatedAt": utc_now(),
        "model": next((r["model"] for r in records), None),
        "upstreamModel": next((r.get("upstreamModel") for r in records if r.get("upstreamModel")), None),
        "promptVersion": RERANK_PROMPT_VERSION,
        "systemPromptSha256": sha256_text(RERANK_SYSTEM_PROMPT),
        "topK": RERANK_TOP_K,
        "topN": RERANK_TOP_N,
        "maxTokens": RERANK_MAX_TOKENS,
        "alpha": load_frozen_profiles()["direct"].agent_blend_alpha,
        "budgets": {"sync": SYNC_BUDGET_S, "async": ASYNC_BUDGET_S},
        "calls": sum(1 for r in records if not r.get("skipped")),
        "firstRunAt": min((r["ranAt"] for r in records), default=None),
        "lastRunAt": max((r["ranAt"] for r in records), default=None),
        "codeFingerprint": files_fingerprint(
            [
                BACKEND_ROOT / "app/features/recommendation/rerank.py",
                BACKEND_ROOT / "app/features/recommendation/explanation_guard.py",
                BACKEND_ROOT / "app/features/recommendation/service.py",
                BACKEND_ROOT / "app/features/recommendation/algorithm.py",
                BENCHMARK_JSON_PATH,
            ],
            REPO_ROOT,
        ),
        "results": results,
        "previousRoundV2": prev,
        "selection": selection,
    }
    return {"summary": summary, "runs": runs_out}


def _f(v: Any, nd: int = 4) -> str:
    return "—" if v is None else f"{v:.{nd}f}"


def _pct(v: Any) -> str:
    return "—" if v is None else f"{v * 100:.1f}%"


def _ms(v: Any) -> str:
    return "—" if v is None else f"{v:,.0f} ms"


def _stat(s: dict[str, Any]) -> str:
    if not s or not s.get("n"):
        return "—"
    return (
        f"Δ={s['meanDelta']:+.4f}, thắng/hoà/thua {s['wins']}/{s['ties']}/{s['losses']}, "
        f"CI95 [{s['bootstrapCI95'][0]:+.4f}, {s['bootstrapCI95'][1]:+.4f}], sign-test p={s['signTestP']:.3f}"
    )


def render_report(bundle: dict[str, Any], analysis: str = "") -> str:
    s = bundle["summary"]
    R = s["results"]

    def table(split: str) -> str:
        r = R.get(split)
        if not r:
            return "_Chưa chạy._"
        d = r["deterministic"]
        lines = [
            "| Cấu hình | Direct nDCG@5 | Rec nDCG@5 | Overall nDCG@5 | P@3 | MRR | Hard viol. | Fallback |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            f"| Deterministic `mode_adaptive_v1` | `{_f(d['direct']['ndcgAt5'])}` | `{_f(d['recommendation']['ndcgAt5'])}` | **`{_f(d['overall']['ndcgAt5'])}`** | `{_f(d['overall']['precisionAt3'])}` | `{_f(d['overall']['mrr'])}` | {_pct(d['overall']['hardConstraintViolationRate'])} | — |",
        ]
        for cfg in CONFIGS:
            e = r.get(cfg)
            if not e:
                continue
            for view, label in (("live", "chờ đủ"), ("async20", "bất đồng bộ, 20 s"), ("sync10", "đồng bộ, 10 s")):
                o = e[view]
                lines.append(
                    f"| v3 `{cfg}` ({label}) | `{_f(o['direct']['ndcgAt5'])}` | `{_f(o['recommendation']['ndcgAt5'])}` | **`{_f(o['overall']['ndcgAt5'])}`** | "
                    f"`{_f(o['overall']['precisionAt3'])}` | `{_f(o['overall']['mrr'])}` | {_pct(o['overall']['hardConstraintViolationRate'])} | {_pct(o['overall']['fallbackRate'])} |"
                )
        return "\n".join(lines)

    def raw_table(split: str) -> str:
        r = R.get(split)
        if not r:
            return ""
        lines = ["| Chỉ số | " + " | ".join(f"`{c}`" for c in CONFIGS if c in r) + " |", "| :--- |" + " :---: |" * sum(c in r for c in CONFIGS)]

        def line(label, fn):
            lines.append(f"| {label} | " + " | ".join(fn(r[c]["raw"]) for c in CONFIGS if c in r) + " |")

        line("Lượt gọi / bỏ qua (1 ứng viên)", lambda x: f"{x['calls']} / {x['skippedSingleCandidate']}")
        line("Valid-JSON / schema-valid", lambda x: f"{_pct(x['validJsonRate'])} / {_pct(x['schemaValidRate'])}")
        line("Lỗi", lambda x: ", ".join(f"{k}: {v}" for k, v in x["errors"].items()) or "0")
        line("Lượt có ID ngoài top-8 (bị loại)", lambda x: f"{x['runsWithIdsOutsideTopK']} {x['idsOutsideTopK'] or ''}")
        line("Claim số liệu kiểm / sai", lambda x: f"{x['numericClaims']} / {len(x['unsupportedNumericClaims'])}")
        line("Giải thích AI được dùng / bị loại", lambda x: f"{x['explanationsUsedLive']} / {x['explanationsRejectedLive']}")
        line("Latency AI mean / P95 / max", lambda x: f"{_ms(x['aiLatencyMs']['mean'])} / {_ms(x['aiLatencyMs']['p95'])} / {_ms(x['aiLatencyMs']['max'])}")
        line("Token prompt / completion TB", lambda x: f"{x['tokens']['promptMean']} / {x['tokens']['completionMean']}")
        line("Vượt 10 s / vượt 20 s", lambda x: f"{x['overSync10']} / {x['overAsync20']}")
        line("Trúng cache gateway", lambda x: str(x["cacheHits"]))
        return "\n".join(lines)

    def stats(split: str) -> str:
        r = R.get(split)
        if not r:
            return ""
        return "\n".join(
            f"- v3 `{c}`: chờ đủ: {_stat(r[c]['pairedVsDeterministic']['live'])}. Bất đồng bộ 20 s: {_stat(r[c]['pairedVsDeterministic']['async20'])}."
            for c in CONFIGS if c in r
        )

    prev = s.get("previousRoundV2") or {}
    prev_lines = "\n".join(
        f"- v2 `{c}` (toàn bộ ứng viên, lần đo 11/12): chờ đủ nDCG@5 `{_f(p['liveNdcg'])}`: {_stat(p['live'])}. "
        f"Latency TB {_ms(p['aiLatencyMs']['mean'])}, {p['completionTokensMean']} completion token, fallback với 10 s {_pct(p['prodFallback'])}."
        for c, p in prev.items()
    )
    sel = s["selection"]
    sel_lines = "\n".join(
        f"- `{c}`: bật bất đồng bộ **{'CÓ' if d['enableAsync'] else 'KHÔNG'}**, dùng đồng bộ **{'CÓ' if d['enableSync'] else 'KHÔNG'}**, "
        f"có ý nghĩa thống kê: **{'có' if d['significant'] else 'không'}**"
        + (f" (trượt: {', '.join(k for k, v in d['checks'].items() if not v)})" if not d["enableAsync"] else "")
        for c, d in sel["decisions"].items()
    ) or "- Chưa có kết quả holdout."
    det_lat = (R.get("test") or R.get("dev") or {}).get("deterministic", {}).get("overall", {})
    return f"""# FINAL-05 — Vòng cải thiện v3: AI chỉ sắp lại top-8 (Faculty AI thật)

- **Model:** `{s['model']}` (gateway định tuyến tới `{s['upstreamModel']}`), `temperature=0`, cache gateway tắt
- **Prompt:** `{s['promptVersion']}` (SHA-256 `{s['systemPromptSha256'][:16]}…`), `max_tokens={s['maxTokens']}`
- **Cố định trước khi chạy:** K={s['topK']} ứng viên gửi đi, AI chọn tối đa N={s['topN']} quán. Trọng số là profile dev-tuned cũ, `alpha={s['alpha']}` cho hybrid. Không tune gì, kể cả trên dev.
- **Thời điểm chạy (UTC):** {s['firstRunAt']} → {s['lastRunAt']} · {s['calls']} lượt gọi live
- **Kết quả v2 trước đó không bị ghi đè:** `../live-faculty-ai/`

**Quy tắc chọn:** {SELECTION_RULE}

## 1. Thay đổi đã làm

1. **Chỉ gửi top-8 của `mode_adaptive_v1`** với trường rút gọn: id, tên, km, rating, số review, giá/người, trạng thái menu, mở cửa, tối đa 2 món khớp, tối đa 4 tag, mức rủi ro review. Prompt v2 trước đây gửi đủ 14 ứng viên với toàn bộ thông tin.
2. **AI chỉ trả thứ tự top-5 và một lý do ngắn cho mỗi quán.** Điểm hiển thị vẫn do thuật toán tính:
   - `agent_only`: dùng thứ tự của AI cho top-5.
   - `hybrid`: xếp theo `0.75·điểm thuật toán + 0.25·điểm theo hạng của AI`.
   - ID ngoài top-8 bị loại. Lý do có số liệu sai bị bỏ và thay bằng giải thích của thuật toán.
3. **Trả deterministic trước, AI cập nhật bất đồng bộ.** `POST /api/v1/recommendations/progressive` trả kết quả thuật toán ngay kèm `refinementId`; client gọi `GET /api/v1/recommendations/refinements/{{id}}` để lấy bản đã sắp lại (timeout 20 s, lỗi thì giữ nguyên kết quả thuật toán). Endpoint cũ không đổi.

## 2. Holdout (12 context, chạy một lần)

{table('test')}

{raw_table('test')}

**Kiểm định cặp so với deterministic (nDCG@5 từng context):**
{stats('test')}

## 3. Dev (24 context, kiểm tra trước holdout, không dùng để tune)

{table('dev')}

{raw_table('dev')}

**Kiểm định cặp:**
{stats('dev')}

## 4. So với vòng v2 và ý nghĩa thống kê của mức tăng cũ

{prev_lines}

Mức tăng nDCG@5 của v2 hybrid (0,980 so với 0,957) đến từ 3/12 context (thắng/hoà/thua 3/8/1), sign-test p = 0,625 và khoảng tin cậy bootstrap 95% chứa 0. Vì vậy **không có ý nghĩa thống kê**: chỉ được nói là "không kém hơn" deterministic, không được nói là "tốt hơn".

## 5. Latency: offline tách riêng với AI

- Deterministic (người dùng nhận kết quả đầu tiên): mean {_f(det_lat.get('avgLatencyMs'), 2)} ms, P95 {_f(det_lat.get('p95LatencyMs'), 2)} ms. Endpoint `progressive` trả về sau đúng khoảng thời gian này.
- AI refinement: xem dòng "Latency AI" ở bảng trên. Thời gian này không chặn kết quả đầu tiên.

## 6. Quyết định

{sel_lines}

{analysis}## Phụ lục

- `raw_runs.jsonl`: các lượt gọi live đã xoá secret. `summary.json`: metric và từng lượt (3 view: chờ đủ / 20 s / 10 s), claim, kiểm định thống kê.
- Tính lại không gọi API: `cd backend && python -m app.features.recommendation.evaluation.live_faculty_eval_v3 --report-only`.
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file")
    ap.add_argument("--model")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--split", choices=("dev", "test"), default="dev")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--eval-timeout", type=float, default=120.0)
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--fake", action="store_true")
    args = ap.parse_args()
    if not args.report_only:
        run_live(args)
    redactor = Redactor([]) if args.fake or not args.env_file else Redactor.from_config(
        LiveAIConfig.resolve(env_file=args.env_file, model_override=args.model), env_file=args.env_file
    )
    bundle = build_summary(args)
    write_json(args.out / "summary.json", bundle, redactor)
    ap_path = args.out / "error_analysis.md"
    analysis = ap_path.read_text(encoding="utf-8").strip() + "\n\n" if ap_path.exists() else ""
    write_text(args.out / "REPORT.md", render_report(bundle, analysis), redactor)
    for split, r in bundle["summary"]["results"].items():
        print(split, "det", r["deterministic"]["overall"]["ndcgAt5"])
        for c in CONFIGS:
            if c in r:
                print(" ", c, "live", r[c]["live"]["overall"]["ndcgAt5"], "async20", r[c]["async20"]["overall"]["ndcgAt5"],
                      "fb20", r[c]["async20"]["overall"]["fallbackRate"], "lat", r[c]["raw"]["aiLatencyMs"], r[c]["pairedVsDeterministic"]["async20"])
    print(json.dumps(bundle["summary"]["selection"]["decisions"], ensure_ascii=False))


if __name__ == "__main__":
    main()
