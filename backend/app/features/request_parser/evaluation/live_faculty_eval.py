"""FINAL-01 live evaluation: Conversational Request Parser with the real Faculty AI.

Usage (from ``backend/``)::

    python -m app.features.request_parser.evaluation.live_faculty_eval --env-file /path/.env --limit 3   # smoke
    python -m app.features.request_parser.evaluation.live_faculty_eval --env-file /path/.env             # full 48
    python -m app.features.request_parser.evaluation.live_faculty_eval --report-only                     # rebuild summary/report

Each utterance is sent to the live model ONCE (``temperature=0``, prompt ``final01-parse-v1``).
The recorded response is then scored in three columns:

A. ``rule_fake``      – offline baseline (FakeRequestParserAgent → rule parser), recomputed + cross-checked
                         against the stored ``evaluation_results.json`` (never overwritten).
B. ``ai_raw_schema``  – model JSON validated with ``AgentRawParseOutput`` + enum/range whitelist only,
                         WITHOUT any rule-parser assistance. Call/JSON/schema failures count as errors.
C. ``final_fallback`` – the production path ``RequestParserService`` (guardrails that reuse the rule
                         parser + rule fallback on agent error) replayed on the same response, under the
                         production timeout (8 s): a live call slower than that is treated as a timeout.
                         ``final_fallback_no_timeout`` is the same path without the timeout cap.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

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
from app.data.contracts import BudgetMode, SearchContextDraft, SearchMode
from app.features.request_parser.algorithm import (
    ALLOWED_AREAS,
    ALLOWED_CUISINES,
    ALLOWED_FLAVORS,
    ALLOWED_OCCASIONS,
    ALLOWED_TIMES,
    FORBIDDEN_HALLUCINATED_KEYS,
    parse_vietnamese_request_deterministically,
)
from app.features.request_parser.evaluation.evaluate_parser import (
    DATASET_PATH,
    RESULTS_JSON_PATH as OFFLINE_RESULTS_PATH,
    TRACKED_FIELDS,
    _normalize_field_val,
)
from app.features.request_parser.prompts import PARSE_PROMPT_VERSION, SYSTEM_PROMPT
from app.features.request_parser.provider import (
    FacultyRequestParserAgent,
    FakeRequestParserAgent,
    RequestParserAgentError,
)
from app.features.request_parser.schemas import AgentRawParseOutput, ParseRequestInput
from app.features.request_parser.service import RequestParserService


BACKEND_ROOT = Path(__file__).resolve().parents[4]
REPO_ROOT = BACKEND_ROOT.parent
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "evaluation" / "final-01-conversational-parser" / "live-faculty-ai"
PRODUCTION_TIMEOUT_S = 8.0  # FacultyRequestParserAgent default timeout_seconds
OLD_ERROR_IDS = ("D16", "R16")
COLUMNS = ("rule_fake", "ai_raw_schema", "final_fallback", "final_fallback_no_timeout")


# --------------------------------------------------------------------------------------
# Scoring (identical rules to evaluate_parser.run_parser_benchmark)
# --------------------------------------------------------------------------------------


def score_draft(expected: dict[str, Any], draft_json: dict[str, Any] | None) -> dict[str, Any]:
    """Score one draft against expected labels. ``None`` = no usable output (counted as wrong)."""

    failed = draft_json is None
    draft_json = draft_json or {}
    exp_mode = expected.get("mode")
    pred_mode = draft_json.get("mode")
    mode_ok = (pred_mode == exp_mode) and not failed

    has_forbidden_key = any(k in draft_json for k in FORBIDDEN_HALLUCINATED_KEYS)
    ungrounded_cold_start = bool(
        draft_json.get("isColdStartCandidate") and not expected.get("isColdStartCandidate", False)
    )
    neg_set = set(_normalize_field_val("negatedTerms", draft_json.get("negatedTerms") or []))
    pred_query_norm = _normalize_field_val("query", draft_json.get("query"))
    leaked_negated_query = bool(pred_query_norm and pred_query_norm in neg_set)
    hallucinated = has_forbidden_key or ungrounded_cold_start or leaked_negated_query

    tp = fp = fn = 0
    exact = mode_ok
    mismatches: list[str] = []
    if failed:
        mismatches.append("NO_OUTPUT")
    elif not mode_ok:
        mismatches.append(f"mode(exp={exp_mode}, pred={pred_mode})")

    for fname in TRACKED_FIELDS:
        if fname not in expected:
            continue
        exp_val = _normalize_field_val(fname, expected[fname])
        pred_val = _normalize_field_val(fname, draft_json.get(fname))
        exp_present = exp_val not in (None, [], False)
        pred_present = pred_val not in (None, [], False)
        if fname in {"cuisines", "flavors", "negatedTerms"} and (exp_present or pred_present):
            exp_items = set(exp_val or [])
            pred_items = set(pred_val or [])
            tp += len(exp_items & pred_items)
            fp += len(pred_items - exp_items)
            fn += len(exp_items - pred_items)
            if exp_items != pred_items:
                exact = False
                mismatches.append(f"{fname}(exp={sorted(exp_items)}, pred={sorted(pred_items)})")
        else:
            if exp_present and pred_present:
                if exp_val == pred_val:
                    tp += 1
                else:
                    fp += 1
                    fn += 1
                    exact = False
                    mismatches.append(f"{fname}(exp={exp_val}, pred={pred_val})")
            elif exp_present and not pred_present:
                fn += 1
                exact = False
                mismatches.append(f"{fname}(exp={exp_val}, pred={pred_val})")
            elif not exp_present and pred_present:
                fp += 1
                exact = False
                mismatches.append(f"{fname}(exp={exp_val}, pred={pred_val})")

    return {
        "predictedMode": pred_mode,
        "modeOk": mode_ok,
        "exactMatch": exact and not failed,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "hallucinated": hallucinated,
        "hallucinationReasons": [
            r
            for r, flag in (
                ("forbidden_key", has_forbidden_key),
                ("ungrounded_cold_start", ungrounded_cold_start),
                ("negated_query_leak", leaked_negated_query),
            )
            if flag
        ],
        "mismatches": mismatches,
    }


# --------------------------------------------------------------------------------------
# Column B: schema-only view of the model output (no rule-parser help)
# --------------------------------------------------------------------------------------


def schema_only_draft(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Validate raw model JSON with the agent schema + whitelist; NO rule-parser merging.

    Raises ``ValidationError`` when the JSON does not satisfy the schema.
    """

    notes: list[str] = []
    forbidden = sorted(k for k in raw if k in FORBIDDEN_HALLUCINATED_KEYS)
    if forbidden:
        notes.append(f"forbidden_keys_dropped={forbidden}")
    parsed = AgentRawParseOutput.model_validate(raw)

    raw_mode = (parsed.mode or "").strip().lower() if parsed.mode else None
    mode = {"direct": SearchMode.DIRECT, "recommendation": SearchMode.RECOMMENDATION}.get(raw_mode or "")

    def keep(values: list[str], allowed: tuple[str, ...], label: str) -> list[str]:
        bad = [v for v in values if v not in allowed]
        if bad:
            notes.append(f"invalid_{label}_dropped={bad}")
        return [v for v in values if v in allowed]

    def keep_one(value: str | None, allowed: tuple[str, ...], label: str) -> str | None:
        if value is not None and value not in allowed:
            notes.append(f"invalid_{label}_dropped={value!r}")
            return None
        return value

    cuisines = keep(parsed.cuisines, ALLOWED_CUISINES, "cuisines")
    flavors = keep(parsed.flavors, ALLOWED_FLAVORS, "flavors")
    occasion = keep_one(parsed.occasion, ALLOWED_OCCASIONS, "occasion")
    time_slot = keep_one(parsed.time, ALLOWED_TIMES, "time")
    area = keep_one(parsed.area_preference, ALLOWED_AREAS, "areaPreference")
    radius = round(float(parsed.radius_km), 2) if parsed.radius_km is not None and 0.2 <= parsed.radius_km <= 20 else None
    diners = int(parsed.diner_count) if parsed.diner_count is not None and 1 <= parsed.diner_count <= 50 else None
    min_rating = float(parsed.min_rating) if parsed.min_rating is not None and 0 <= parsed.min_rating <= 5 else None
    budget = int(parsed.budget_amount) if parsed.budget_amount is not None and 10_000 <= parsed.budget_amount <= 10_000_000 else None
    budget_mode = parsed.budget_mode if budget is not None else None
    if budget is not None and budget_mode is None:
        budget_mode = BudgetMode.PER_PERSON
    per_person = total = None
    if budget is not None:
        eff = diners or 1
        if budget_mode == BudgetMode.TOTAL:
            total, per_person = budget, max(1, round(budget / eff))
        else:
            per_person, total = budget, budget * eff
    query = " ".join(parsed.query.split()) if parsed.query and parsed.query.strip() else None
    if mode == SearchMode.DIRECT and not query:
        mode = None
        notes.append("direct_without_query→null")

    draft = SearchContextDraft(
        mode=mode,
        query=query,
        cuisines=cuisines,
        flavors=flavors,
        occasion=occasion,
        time=time_slot,
        area_preference=area,
        radius_km=radius,
        budget_amount=budget,
        budget_mode=budget_mode,
        per_person_budget=per_person,
        total_budget=total,
        diner_count=diners,
        min_rating=min_rating,
        open_now=parsed.open_now,
        is_cold_start_candidate=parsed.is_cold_start_candidate,
        negated_terms=list(dict.fromkeys(parsed.negated_terms)),
    )
    dumped = draft.model_dump(mode="json", by_alias=True)
    for key in forbidden:  # keep forbidden keys visible to the hallucination metric
        dumped[key] = raw[key]
    return dumped, notes


class ReplayAgent:
    """Feeds a recorded live response into RequestParserService without a second API call."""

    def __init__(self, model_version: str, raw: dict[str, Any] | None, error: str | None) -> None:
        self._model_version = model_version
        self._raw = raw
        self._error = error

    @property
    def model_version(self) -> str:
        return self._model_version

    @property
    def prompt_version(self) -> str:
        return PARSE_PROMPT_VERSION

    def parse(self, text: str, *, entry_mode_hint: SearchMode | None = None) -> dict[str, Any]:
        if self._error is not None or self._raw is None:
            raise RequestParserAgentError(self._error or "no output")
        return dict(self._raw)


def run_final_path(text: str, model: str, raw: dict[str, Any] | None, error: str | None) -> dict[str, Any]:
    service = RequestParserService(agent=ReplayAgent(model, raw, error), persist_runs=False, ai_policy="always")
    t0 = time.perf_counter()
    try:
        result = service.parse_request(ParseRequestInput(text=text))
    except Exception as exc:  # noqa: BLE001 - would be an HTTP 500 in production
        return {
            "draft": None,
            "usedAgent": None,
            "parseStatus": "unhandled_exception",
            "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            "localLatencyMs": round((time.perf_counter() - t0) * 1000.0, 3),
            "warnings": [],
            "clarificationQuestions": [],
        }
    return {
        "draft": result.search_context_draft.model_dump(mode="json", by_alias=True),
        "usedAgent": result.used_agent,
        "parseStatus": result.parse_status,
        "error": None,
        "localLatencyMs": round((time.perf_counter() - t0) * 1000.0, 3),
        "warnings": result.warnings,
        "clarificationQuestions": result.clarification_questions,
    }


# --------------------------------------------------------------------------------------
# Running
# --------------------------------------------------------------------------------------


def _fake_responder(body: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(body["messages"][-1]["content"])
    return FakeRequestParserAgent().parse(payload["text"])


def run_live(args: argparse.Namespace) -> None:
    out_dir: Path = args.out
    raw_path = out_dir / "raw_runs.jsonl"
    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if args.ids:
        wanted = set(args.ids.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    if args.limit:
        cases = cases[: args.limit]

    if args.fake:
        config = LiveAIConfig(base_url="https://fake.invalid/v1", api_key="fake-key-not-secret", model="fake-transport")
        inner: httpx.BaseTransport = make_fake_transport(_fake_responder)
    else:
        config = LiveAIConfig.resolve(env_file=args.env_file, model_override=args.model)
        inner = default_transport()
    redactor = Redactor.from_config(config, env_file=args.env_file)

    done = {r["id"] for r in read_jsonl(raw_path)} if not args.rerun else set()
    if args.rerun and raw_path.exists():
        raw_path.unlink()

    for case in cases:
        if case["id"] in done:
            continue
        transport = RecordingTransport(inner)
        client = httpx.Client(transport=transport, timeout=args.eval_timeout)
        agent = FacultyRequestParserAgent(
            api_base_url=config.base_url,
            api_key=config.api_key,
            model_name=config.model,
            prompt_version=PARSE_PROMPT_VERSION,
            http_client=client,
        )
        agent_error = None
        try:
            agent.parse(case["text"])
        except RequestParserAgentError as exc:
            agent_error = str(exc)
        finally:
            client.close()
        call = transport.calls[-1] if transport.calls else None
        info = classify_completion(call)
        record = {
            "id": case["id"],
            "category": case["category"],
            "text": case["text"],
            "expected": case["expected"],
            "ranAt": call.started_at if call else utc_now(),
            "model": config.model,
            "promptVersion": PARSE_PROMPT_VERSION,
            "temperature": 0.0,
            "evalTimeoutS": args.eval_timeout,
            "agentError": agent_error,
            **info,
        }
        append_jsonl(raw_path, record, redactor)
        status = info["errorType"] or "ok"
        print(f"[{case['id']}] {status} {info['aiLatencyMs']} ms", flush=True)
        if args.sleep:
            time.sleep(args.sleep)


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    out_dir: Path = args.out
    records = read_jsonl(out_dir / "raw_runs.jsonl")
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in records}
    offline = json.loads(OFFLINE_RESULTS_PATH.read_text(encoding="utf-8"))
    offline_cases = {c["id"]: c for c in offline["cases"]}

    rule_service = RequestParserService(agent=FakeRequestParserAgent(), persist_runs=False, ai_policy="always")
    per_case: list[dict[str, Any]] = []
    for case in dataset:
        rec = by_id.get(case["id"])
        row: dict[str, Any] = {"id": case["id"], "category": case["category"], "text": case["text"], "expected": case["expected"]}

        t0 = time.perf_counter()
        rule = rule_service.parse_request(ParseRequestInput(text=case["text"]))
        rule_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        rule_draft = rule.search_context_draft.model_dump(mode="json", by_alias=True)
        row["rule_fake"] = {**score_draft(case["expected"], rule_draft), "draft": rule_draft, "latencyMs": rule_ms}

        if rec is None:
            row["notRun"] = True
            per_case.append(row)
            continue
        row["notRun"] = False
        row["live"] = {
            k: rec.get(k)
            for k in ("ranAt", "errorType", "errorMessage", "httpStatus", "aiLatencyMs", "usage", "finishReason", "servedModel", "upstreamModel", "cacheHit", "serverDurationMs", "content")
        }
        raw = rec.get("parsedJson")
        call_error = rec.get("errorType")

        # Column B
        b_draft = None
        b_notes: list[str] = []
        schema_error = None
        if raw is not None:
            try:
                b_draft, b_notes = schema_only_draft(raw)
            except ValidationError as exc:
                schema_error = f"ValidationError: {exc.errors()[:3]}"
        row["ai_raw_schema"] = {
            **score_draft(case["expected"], b_draft),
            "draft": b_draft,
            "schemaValid": b_draft is not None,
            "schemaError": schema_error,
            "notes": b_notes,
            "rawForbiddenKeys": sorted(k for k in (raw or {}) if k in FORBIDDEN_HALLUCINATED_KEYS),
        }

        # Column C (production policy: timeout cap) and C' (no cap)
        latency = rec.get("aiLatencyMs") or 0.0
        timed_out_prod = call_error is None and latency > PRODUCTION_TIMEOUT_S * 1000
        for col, apply_cap in (("final_fallback", True), ("final_fallback_no_timeout", False)):
            err = None
            if call_error is not None:
                err = f"{call_error}: {rec.get('errorMessage')}"
            elif apply_cap and timed_out_prod:
                err = f"simulated production timeout ({latency:.0f} ms > {PRODUCTION_TIMEOUT_S * 1000:.0f} ms)"
            final = run_final_path(case["text"], rec["model"], raw if err is None else None, err)
            ai_wait = min(latency, PRODUCTION_TIMEOUT_S * 1000) if apply_cap else latency
            row[col] = {
                **score_draft(case["expected"], final["draft"]),
                "draft": final["draft"],
                "usedAgent": final["usedAgent"],
                "fallback": final["usedAgent"] is False,
                "parseStatus": final["parseStatus"],
                "unhandledError": final["error"],
                "clarificationQuestions": final["clarificationQuestions"],
                "warnings": final["warnings"],
                "endToEndLatencyMs": round(ai_wait + final["localLatencyMs"], 1),
                "simulatedTimeout": bool(apply_cap and timed_out_prod),
            }
        per_case.append(row)

    ran = [r for r in per_case if not r["notRun"]]

    def aggregate(col: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(rows)
        if n == 0:
            return {"n": 0}
        cats = ("direct", "recommendation", "ambiguous")
        tp = sum(r[col]["tp"] for r in rows)
        fp = sum(r[col]["fp"] for r in rows)
        fn = sum(r[col]["fn"] for r in rows)
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec_ = tp / (tp + fn) if tp + fn else 1.0
        f1 = 2 * prec * rec_ / (prec + rec_) if prec + rec_ else 0.0
        out: dict[str, Any] = {
            "n": n,
            "modeAccuracy": round(sum(r[col]["modeOk"] for r in rows) / n, 4),
            "perCategoryModeAccuracy": {
                c: round(sum(r[col]["modeOk"] for r in rows if r["category"] == c) / max(1, sum(1 for r in rows if r["category"] == c)), 4)
                for c in cats
            },
            "fieldPrecision": round(prec, 4),
            "fieldRecall": round(rec_, 4),
            "fieldF1": round(f1, 4),
            "exactContextRate": round(sum(r[col]["exactMatch"] for r in rows) / n, 4),
            "hallucinatedFieldRate": round(sum(r[col]["hallucinated"] for r in rows) / n, 4),
            "exactFailIds": [r["id"] for r in rows if not r[col]["exactMatch"]],
        }
        if col == "rule_fake":
            lat = [r[col]["latencyMs"] for r in rows]
            out["avgLatencyMs"] = round(sum(lat) / n, 3)
            out["p95LatencyMs"] = p95(lat)
        if col == "ai_raw_schema":
            out["validJsonRate"] = round(sum(r["live"]["errorType"] is None for r in rows) / n, 4)
            out["schemaValidRate"] = round(sum(r[col]["schemaValid"] for r in rows) / n, 4)
            out["rawForbiddenKeyCases"] = sum(bool(r[col]["rawForbiddenKeys"]) for r in rows)
            out["invalidValueDroppedCases"] = sum(any(nn.startswith("invalid_") for nn in r[col]["notes"]) for r in rows)
            errs: dict[str, int] = {}
            for r in rows:
                et = r["live"]["errorType"] or ("schema_error" if not r[col]["schemaValid"] else None)
                if et:
                    errs[et] = errs.get(et, 0) + 1
            out["errorBreakdown"] = errs
            ok_lat = [r["live"]["aiLatencyMs"] for r in rows if r["live"]["errorType"] is None]
            all_lat = [r["live"]["aiLatencyMs"] for r in rows if r["live"]["aiLatencyMs"] is not None]
            out["aiLatencyMsSuccessful"] = {"mean": mean(ok_lat), "p95": p95(ok_lat), "max": max(ok_lat) if ok_lat else None}
            out["aiLatencyMsAllCalls"] = {"mean": mean(all_lat), "p95": p95(all_lat)}
            out["callsOverProductionTimeout"] = sum(1 for v in all_lat if v > PRODUCTION_TIMEOUT_S * 1000)
            toks = [r["live"]["usage"] for r in rows if r["live"].get("usage")]
            out["tokens"] = {
                "promptMean": mean([t.get("prompt_tokens", 0) for t in toks]),
                "completionMean": mean([t.get("completion_tokens", 0) for t in toks]),
            }
        if col.startswith("final_fallback"):
            out["fallbackRate"] = round(sum(r[col]["fallback"] for r in rows) / n, 4)
            out["unhandledExceptionCount"] = sum(1 for r in rows if r[col]["unhandledError"])
            out["simulatedTimeoutCount"] = sum(1 for r in rows if r[col]["simulatedTimeout"])
            lat = [r[col]["endToEndLatencyMs"] for r in rows]
            out["endToEndLatencyMs"] = {"mean": mean(lat), "p95": p95(lat)}
        return out

    columns = {col: aggregate(col, ran) for col in COLUMNS}
    columns["rule_fake_all48"] = aggregate("rule_fake", per_case)

    baseline_check = {
        "storedModeAccuracy": offline["modeAccuracy"],
        "storedFieldF1": offline["fieldF1"],
        "storedExactContextRate": offline["exactContextRate"],
        "recomputedModeAccuracy": columns["rule_fake_all48"]["modeAccuracy"],
        "recomputedFieldF1": columns["rule_fake_all48"]["fieldF1"],
        "recomputedExactContextRate": columns["rule_fake_all48"]["exactContextRate"],
        "storedAvgLatencyMs": offline["avgLatencyMs"],
        "storedP95LatencyMs": offline["p95LatencyMs"],
        "storedFailIds": [c["id"] for c in offline["cases"] if not c["exactMatch"]],
    }
    baseline_check["reproduced"] = (
        baseline_check["storedModeAccuracy"] == baseline_check["recomputedModeAccuracy"]
        and baseline_check["storedFieldF1"] == baseline_check["recomputedFieldF1"]
        and baseline_check["storedExactContextRate"] == baseline_check["recomputedExactContextRate"]
    )

    old_fail = set(baseline_check["storedFailIds"])
    new_errors = {
        col: [r["id"] for r in ran if not r[col]["exactMatch"] and r["id"] not in old_fail]
        for col in ("ai_raw_schema", "final_fallback", "final_fallback_no_timeout")
    }
    first = records[0] if records else {}
    summary = {
        "task": "FINAL-01 Conversational Request Parser — live Faculty AI",
        "generatedAt": utc_now(),
        "datasetPath": str(DATASET_PATH.relative_to(REPO_ROOT)),
        "datasetSize": len(dataset),
        "runsRecorded": len(records),
        "notRunIds": [r["id"] for r in per_case if r["notRun"]],
        "liveConfig": {
            "model": first.get("model"),
            "servedModel": next((r.get("servedModel") for r in records if r.get("servedModel")), None),
            "upstreamModel": next((r.get("upstreamModel") for r in records if r.get("upstreamModel")), None),
            "gatewayCacheHits": sum(1 for r in records if r.get("cacheHit")),
            "promptVersion": PARSE_PROMPT_VERSION,
            "systemPromptSha256": sha256_text(SYSTEM_PROMPT),
            "temperature": 0.0,
            "responseFormat": "json_object",
            "evalTimeoutS": first.get("evalTimeoutS"),
            "productionTimeoutS": PRODUCTION_TIMEOUT_S,
            "firstRunAt": min((r["ranAt"] for r in records), default=None),
            "lastRunAt": max((r["ranAt"] for r in records), default=None),
            "apiHost": args.api_host,
        },
        "codeFingerprint": files_fingerprint(
            [
                BACKEND_ROOT / "app/features/request_parser/prompts.py",
                BACKEND_ROOT / "app/features/request_parser/algorithm.py",
                BACKEND_ROOT / "app/features/request_parser/provider.py",
                BACKEND_ROOT / "app/features/request_parser/service.py",
                DATASET_PATH,
            ],
            REPO_ROOT,
        ),
        "offlineBaselineCheck": baseline_check,
        "columns": columns,
        "oldErrors": {
            cid: {
                col: {
                    "exactMatch": next(r for r in per_case if r["id"] == cid).get(col, {}).get("exactMatch"),
                    "mismatches": next(r for r in per_case if r["id"] == cid).get(col, {}).get("mismatches"),
                }
                for col in COLUMNS
            }
            for cid in OLD_ERROR_IDS
        },
        "newErrorIds": new_errors,
    }
    return {"summary": summary, "cases": per_case}


# --------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:.2f}%"


def _ms(v: float | None) -> str:
    return "—" if v is None else f"{v:,.1f} ms"


def render_report(bundle: dict[str, Any], analysis: str = "") -> str:
    s = bundle["summary"]
    cases = bundle["cases"]
    cols = s["columns"]
    A, B, C, C2 = cols["rule_fake"], cols["ai_raw_schema"], cols["final_fallback"], cols["final_fallback_no_timeout"]
    A48 = cols["rule_fake_all48"]
    cfg = s["liveConfig"]
    n = B.get("n", 0)

    def row(label: str, key: str, fmt=_pct, sub: str | None = None) -> str:
        def g(c: dict[str, Any]) -> Any:
            v = c.get(key) if sub is None else (c.get(key) or {}).get(sub)
            return v

        return f"| {label} | {fmt(g(A))} | {fmt(g(B))} | {fmt(g(C))} | {fmt(g(C2))} |"

    cat_rows = "\n".join(
        f"| — nhóm `{c}` | {_pct(A['perCategoryModeAccuracy'][c])} | {_pct(B['perCategoryModeAccuracy'][c])} | {_pct(C['perCategoryModeAccuracy'][c])} | {_pct(C2['perCategoryModeAccuracy'][c])} |"
        for c in ("direct", "recommendation", "ambiguous")
    ) if n else ""

    def case_line(cid: str) -> str:
        r = next(x for x in cases if x["id"] == cid)
        if r["notRun"]:
            return f"| `{cid}` | chưa chạy | | | |"
        parts = []
        for col in ("rule_fake", "ai_raw_schema", "final_fallback"):
            c = r[col]
            parts.append("✅ khớp" if c["exactMatch"] else "❌ " + "; ".join(c["mismatches"]))
        return f"| `{cid}` | {r['text']} | {parts[0]} | {parts[1]} | {parts[2]} |"

    old_rows = "\n".join(case_line(cid) for cid in OLD_ERROR_IDS)
    new_ids = sorted(set(s["newErrorIds"]["ai_raw_schema"]) | set(s["newErrorIds"]["final_fallback"]))
    new_rows = "\n".join(case_line(cid) for cid in new_ids) or "| — | Không có lỗi mới | | | |"

    errors = B.get("errorBreakdown") or {}
    err_text = ", ".join(f"`{k}`: {v}" for k, v in errors.items()) or "không có"
    failed_runs = [r for r in cases if not r["notRun"] and r["live"]["errorType"]]
    failed_lines = "\n".join(
        f"- `{r['id']}`: `{r['live']['errorType']}` — {str(r['live']['errorMessage'])[:200]}" for r in failed_runs
    ) or "- Không có lượt gọi lỗi."
    unhandled = [r for r in cases if not r["notRun"] and r["final_fallback_no_timeout"]["unhandledError"]]
    unhandled_lines = "\n".join(f"- `{r['id']}`: {r['final_fallback_no_timeout']['unhandledError']}" for r in unhandled) or "- Không có."

    bc = s["offlineBaselineCheck"]
    verdict_ai_better = (B.get("exactContextRate") or 0) > A["exactContextRate"]

    return f"""# FINAL-01 — Conversational Request Parser chạy bằng Faculty AI thật

- **Owner:** Nguyễn Trọng Trực · **Reviewer:** Nguyễn Thiên Vũ
- **Dataset:** `{s['datasetPath']}`: {s['datasetSize']} câu, giữ nguyên nhãn và cách chia hiện có
- **Model:** `{cfg['model']}` (gateway LiteLLM định tuyến tới `{cfg['upstreamModel']}`) · host `{cfg['apiHost']}` · `temperature=0` · `response_format=json_object`
- **Prompt:** `{cfg['promptVersion']}` (SHA-256 system prompt `{cfg['systemPromptSha256'][:16]}…`), cố định cho cả lần chạy
- **Thời điểm chạy (UTC):** {cfg['firstRunAt']} → {cfg['lastRunAt']}
- **Số lượt:** {s['runsRecorded']}/{s['datasetSize']} lượt gọi live (mỗi câu gọi đúng 1 lần). Lượt chưa chạy: {', '.join(s['notRunIds']) or 'không có'}
- **Cache gateway:** mọi lượt gửi `cache: {{"no-cache": true}}` để LiteLLM không trả lại kết quả đã cache. Số lượt trúng cache: **{cfg['gatewayCacheHits']}**. Lần chạy đầu chưa tắt cache nên bị loại, file lưu ở `archive/` để đối chiếu và không dùng tính metric
- **Timeout:** lúc đánh giá cho phép tối đa {cfg['evalTimeoutS']} s để đo đúng độ trễ thật; cột *Cuối (prod)* áp lại timeout production {cfg['productionTimeoutS']:.0f} s của `FacultyRequestParserAgent`

## 1. Cách đọc 4 cột

| Cột | Ý nghĩa |
| :--- | :--- |
| **A. Rule/Fake (offline)** | `FakeRequestParserAgent` → rule parser `rule-parser-vi-v1`. Chạy lại để đối chiếu với baseline đã lưu: {'**khớp**' if bc['reproduced'] else '**KHÔNG khớp**'} (mode {_pct(bc['storedModeAccuracy'])}, F1 {_pct(bc['storedFieldF1'])}, exact {_pct(bc['storedExactContextRate'])}). |
| **B. AI thô sau kiểm schema** | JSON của model chỉ qua `AgentRawParseOutput` và whitelist enum/khoảng giá trị, **không** có trợ giúp từ rule parser. Lượt lỗi gọi/JSON/schema bị tính là sai (vẫn nằm trong mẫu số). |
| **C. Cuối sau fallback (prod)** | Đúng đường production `RequestParserService`: guardrail (có dùng rule parser cho phủ định/cold-start) + fallback rule khi agent lỗi, **với timeout {cfg['productionTimeoutS']:.0f} s**. Lượt AI chậm hơn {cfg['productionTimeoutS']:.0f} s được coi là timeout nên dùng fallback. |
| **C′. Cuối, không giới hạn timeout** | Như C nhưng chờ AI trả lời hết. Cho thấy chất lượng AI + guardrail nếu tăng timeout. |

## 2. Bảng chỉ số ({n} câu đã chạy live)

| Metric | A. Rule/Fake | B. AI thô + schema | C. Cuối (prod, timeout {cfg['productionTimeoutS']:.0f} s) | C′. Cuối (không timeout) |
| :--- | :---: | :---: | :---: | :---: |
{row('Mode accuracy', 'modeAccuracy')}
{cat_rows}
{row('Field precision', 'fieldPrecision')}
{row('Field recall', 'fieldRecall')}
{row('Field F1', 'fieldF1')}
{row('Exact-context rate', 'exactContextRate')}
{row('Hallucinated-field rate', 'hallucinatedFieldRate')}
| Valid-JSON rate | — (không gọi AI) | {_pct(B.get('validJsonRate'))} | — | — |
| Schema-valid rate | — | {_pct(B.get('schemaValidRate'))} | — | — |
| Fallback rate | — | — | {_pct(C.get('fallbackRate'))} | {_pct(C2.get('fallbackRate'))} |
| Lỗi chưa bắt (HTTP 500 nếu ở production) | 0 | — | {C.get('unhandledExceptionCount', '—')} | {C2.get('unhandledExceptionCount', '—')} |

Lượt lỗi phía AI (cột B): {err_text}. JSON chứa khoá cấm (`lat`, `restaurantId`, …) ở {B.get('rawForbiddenKeyCases', 0)} lượt; giá trị ngoài whitelist bị loại ở {B.get('invalidValueDroppedCases', 0)} lượt.

## 3. Latency: offline tách riêng với AI thật

| Loại | Mean | P95 | Ghi chú |
| :--- | :---: | :---: | :--- |
| Offline baseline đã lưu (rule/fake) | {bc['storedAvgLatencyMs']:.3f} ms | {bc['storedP95LatencyMs']:.3f} ms | Đo trong `evaluation_results.json`, không có mạng |
| Offline đo lại lần này (rule/fake) | {A48['avgLatencyMs']:.3f} ms | {A48['p95LatencyMs']:.3f} ms | Cùng máy chạy live |
| **Faculty AI thật: một lượt gọi API (thành công)** | **{_ms(B['aiLatencyMsSuccessful']['mean'])}** | **{_ms(B['aiLatencyMsSuccessful']['p95'])}** | max {_ms(B['aiLatencyMsSuccessful']['max'])}; trung bình {B['tokens']['promptMean']} prompt token / {B['tokens']['completionMean']} completion token |
| Faculty AI thật: mọi lượt gọi | {_ms(B['aiLatencyMsAllCalls']['mean'])} | {_ms(B['aiLatencyMsAllCalls']['p95'])} | Gồm cả lượt lỗi |
| Đầu-cuối C (prod, timeout {cfg['productionTimeoutS']:.0f} s) | {_ms(C['endToEndLatencyMs']['mean'])} | {_ms(C['endToEndLatencyMs']['p95'])} | AI bị cắt ở {cfg['productionTimeoutS']:.0f} s, cộng thời gian guardrail/fallback cục bộ |
| Đầu-cuối C′ (không timeout) | {_ms(C2['endToEndLatencyMs']['mean'])} | {_ms(C2['endToEndLatencyMs']['p95'])} | |

**{B.get('callsOverProductionTimeout', 0)}/{n}** lượt gọi AI vượt timeout production {cfg['productionTimeoutS']:.0f} s.

## 4. Hai lỗi cũ D16 và R16

| ID | Câu | A. Rule/Fake | B. AI thô + schema | C. Cuối (prod) |
| :--- | :--- | :--- | :--- | :--- |
{old_rows}

## 5. Lỗi mới của live model (sai ở B hoặc C nhưng đúng ở baseline)

| ID | Câu | A. Rule/Fake | B. AI thô + schema | C. Cuối (prod) |
| :--- | :--- | :--- | :--- | :--- |
{new_rows}

Lượt gọi lỗi:
{failed_lines}

Lỗi chưa được bắt trong đường production (không timeout):
{unhandled_lines}

{analysis}## 6. Chênh lệch so với offline baseline

| Metric | A → B | A → C (prod) |
| :--- | :---: | :---: |
| Mode accuracy | {_delta(A, B, 'modeAccuracy')} | {_delta(A, C, 'modeAccuracy')} |
| Field F1 | {_delta(A, B, 'fieldF1')} | {_delta(A, C, 'fieldF1')} |
| Exact-context | {_delta(A, B, 'exactContextRate')} | {_delta(A, C, 'exactContextRate')} |
| Hallucinated-field | {_delta(A, B, 'hallucinatedFieldRate')} | {_delta(A, C, 'hallucinatedFieldRate')} |

## 7. Giới hạn

1. Nhãn của 48 câu được viết cùng lúc với rule parser, nên baseline rule/fake có lợi thế "học đúng đề". AI không được tune theo bộ này: prompt giữ nguyên `{cfg['promptVersion']}`.
2. Mỗi câu chỉ gọi 1 lần với `temperature=0`. Chưa đo độ dao động giữa nhiều lần chạy hay theo giờ cao điểm của server khoa.
3. Latency phụ thuộc tải của server `{cfg['apiHost']}` lúc chạy ({cfg['firstRunAt']} → {cfg['lastRunAt']} UTC) và đường mạng từ máy chạy.
4. Hallucinated-field rate dùng đúng định nghĩa của baseline (khoá cấm, cold-start không có căn cứ, món phủ định lọt vào `query`). Giá trị ngoài whitelist được báo riêng ở mục 2.
5. Cột C mô phỏng timeout production bằng latency thật đã đo, thay vì gọi lại API với timeout {cfg['productionTimeoutS']:.0f} s. Mỗi câu vẫn chỉ tốn đúng 1 lượt gọi.

## 8. Kết luận có thể bảo vệ khi vấn đáp

{_conclusion(A, B, C, C2, cfg, verdict_ai_better)}

## 9. File đi kèm

- `raw_runs.jsonl`: mỗi dòng là 1 lượt gọi live (input, expected, nội dung model trả về, usage, latency, lỗi). Đã xoá secret và không lưu header.
- `summary.json`: toàn bộ metric + chấm điểm từng câu cho cả 4 cột.
- Tái lập: `cd backend && python -m app.features.request_parser.evaluation.live_faculty_eval --report-only`. Lệnh này tính lại từ `raw_runs.jsonl` và không gọi API.
"""


def _delta(a: dict[str, Any], b: dict[str, Any], key: str) -> str:
    if a.get(key) is None or b.get(key) is None:
        return "—"
    d = (b[key] - a[key]) * 100
    return f"{d:+.2f} điểm %"


def _conclusion(A, B, C, C2, cfg, ai_better: bool) -> str:
    lines = []
    lines.append(
        f"- AI thô (`{cfg['model']}`) đạt exact-context {_pct(B.get('exactContextRate'))} và field F1 {_pct(B.get('fieldF1'))}, "
        f"so với rule/fake {_pct(A['exactContextRate'])} / {_pct(A['fieldF1'])}. "
        + ("AI thô **tốt hơn** baseline trên bộ này." if ai_better else "AI thô **chưa vượt** baseline rule trên bộ này, nên không thể nói LLM \"tốt hơn\".")
    )
    lines.append(
        f"- Với timeout production {cfg['productionTimeoutS']:.0f} s, fallback rate là {_pct(C.get('fallbackRate'))}. "
        f"Kết quả cuối có exact-context {_pct(C.get('exactContextRate'))} và hallucinated-field {_pct(C.get('hallucinatedFieldRate'))}. "
        "Nhờ guardrail và fallback, hệ thống vẫn trả về bản nháp hợp lệ để người dùng xác nhận."
    )
    lines.append(
        f"- Một lượt gọi AI mất trung bình {_ms(B['aiLatencyMsSuccessful']['mean'])} (P95 {_ms(B['aiLatencyMsSuccessful']['p95'])}). "
        "Con số này lớn hơn rule parser (< 1 ms) khoảng 4 bậc độ lớn, nên latency offline 1–2 ms không đại diện cho trải nghiệm khi bật AI."
    )
    lines.append(
        "- Đề xuất: giữ rule parser làm đường mặc định hoặc fallback. Chỉ bật AI khi đã chỉnh timeout và UI chờ phù hợp, "
        "và không dùng kết quả fake làm bằng chứng cho chất lượng AI."
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", default=None, help="dotenv with AI_API_BASE_URL / AI_API_KEY / AI_TEXT_MODEL (never copied)")
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--limit", type=int, default=0, help="only first N cases (smoke test)")
    parser.add_argument("--ids", default="", help="comma separated case ids")
    parser.add_argument("--eval-timeout", type=float, default=90.0)
    parser.add_argument("--sleep", type=float, default=0.0)
    parser.add_argument("--rerun", action="store_true", help="discard existing raw_runs.jsonl")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--fake", action="store_true", help="offline dry run against a mock endpoint")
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
            prev = read_jsonl(args.out / "raw_runs.jsonl")
            args.api_host = (json.loads((args.out / "summary.json").read_text(encoding="utf-8"))["summary"]["liveConfig"]["apiHost"]
                             if (args.out / "summary.json").exists() else "unknown")
            redactor = Redactor([])
            if not prev:
                raise
    bundle = build_summary(args)
    write_json(args.out / "summary.json", bundle, redactor)
    analysis_path = args.out / "error_analysis.md"
    analysis = analysis_path.read_text(encoding="utf-8").strip() + "\n\n" if analysis_path.exists() else ""
    write_text(args.out / "REPORT.md", render_report(bundle, analysis), redactor)
    cols = bundle["summary"]["columns"]
    for col in COLUMNS:
        c = cols[col]
        if c.get("n"):
            print(f"{col:28s} mode={c['modeAccuracy']:.4f} F1={c['fieldF1']:.4f} exact={c['exactContextRate']:.4f} halluc={c['hallucinatedFieldRate']:.4f}")


if __name__ == "__main__":
    main()
