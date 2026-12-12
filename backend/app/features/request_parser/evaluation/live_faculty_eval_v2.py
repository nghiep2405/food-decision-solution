"""FINAL-01 improvement round: prompt ``final01-parse-v2`` + rule-first merge + gating, live Faculty AI.

Usage (from ``backend/``)::

    python -m app.features.request_parser.evaluation.live_faculty_eval_v2 --env-file /path/.env --limit 2   # smoke
    python -m app.features.request_parser.evaluation.live_faculty_eval_v2 --env-file /path/.env
    python -m app.features.request_parser.evaluation.live_faculty_eval_v2 --report-only

Calls made (each exactly once, gateway cache bypassed):
- prompt v2 on all 48 sentences of ``dataset_vi_45.json`` and all 24 of ``dataset_vi_fresh_24.json``;
- prompt v1 on the 24 fresh sentences (v1 on the 48 is the earlier run in ``../live-faculty-ai/raw_runs.jsonl``).

Policies scored from the same recorded responses (production timeout 8 s applied):
``rule`` · ``v1_always`` (earlier production path) · ``v2_raw`` (schema only) · ``v2_always`` (merge+guardrail
for every request) · ``v2_gated`` (AI only when rule confidence < 0.80; otherwise rule, no call).

Honesty note: the v2 prompt conventions and guardrails were designed after reading the v1 errors on the
48 sentences, so results on the 48 are optimistic. ``dataset_vi_fresh_24.json`` was written and hashed
(see summary) before any v2 call and is the unbiased check.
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
from app.data.contracts import SearchMode
from app.features.request_parser.algorithm import (
    RULE_CONFIDENT_THRESHOLD,
    parse_vietnamese_request_deterministically,
)
from app.features.request_parser.evaluation.live_faculty_eval import (
    DATASET_PATH,
    DEFAULT_OUT_DIR as V1_OUT_DIR,
    PRODUCTION_TIMEOUT_S,
    schema_only_draft,
    score_draft,
)
from app.features.request_parser.prompts import (
    PARSE_PROMPT_VERSION,
    PARSE_PROMPT_VERSION_V2,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_V2,
)
from app.features.request_parser.provider import (
    FacultyRequestParserAgent,
    FakeRequestParserAgent,
    RequestParserAgentError,
)
from app.features.request_parser.schemas import ParseRequestInput
from app.features.request_parser.service import RequestParserService


BACKEND_ROOT = Path(__file__).resolve().parents[4]
REPO_ROOT = BACKEND_ROOT.parent
FRESH_PATH = Path(__file__).resolve().parent / "dataset_vi_fresh_24.json"
FRESH_SHA256_AT_CREATION = "f016c86f2cf298dd0cd687cba0bb7346b236cd74cafeca915ba94c4dfea034ed"
FRESH_CREATED_AT = "2026-12-12T07:10:28Z"
DEFAULT_OUT_DIR = V1_OUT_DIR.parent / "live-faculty-ai-v2"
POLICIES = ("rule", "v1_always", "v2_raw", "v2_always", "v2_gated")
POLICY_LABELS = {
    "rule": "Rule parser (offline)",
    "v1_always": "v1: luôn gọi AI (lần đo trước)",
    "v2_raw": "v2: AI thô + schema",
    "v2_always": "v2: luôn gọi AI + merge/guardrail",
    "v2_gated": "v2: chỉ gọi AI khi rule kém tự tin",
}


class ReplayAgent:
    def __init__(self, model: str, prompt_version: str, raw: dict[str, Any] | None, error: str | None) -> None:
        self._model, self._pv, self._raw, self._error = model, prompt_version, raw, error

    @property
    def model_version(self) -> str:
        return self._model

    @property
    def prompt_version(self) -> str:
        return self._pv

    def parse(self, text: str, *, entry_mode_hint: SearchMode | None = None) -> dict[str, Any]:
        if self._error is not None or self._raw is None:
            raise RequestParserAgentError(self._error or "no output")
        return dict(self._raw)


def _datasets() -> dict[str, list[dict[str, Any]]]:
    return {
        "main48": json.loads(DATASET_PATH.read_text(encoding="utf-8")),
        "fresh24": json.loads(FRESH_PATH.read_text(encoding="utf-8")),
    }


def _fake_responder(body: dict[str, Any]) -> dict[str, Any]:
    content = body["messages"][-1]["content"]
    text = content.split(": ", 1)[1] if content.startswith("Câu") else json.loads(content)["text"]
    return FakeRequestParserAgent().parse(text)


def run_live(args: argparse.Namespace) -> None:
    raw_path: Path = args.out / "raw_runs.jsonl"
    if args.rerun and raw_path.exists():
        raw_path.unlink()
    done = {(r["dataset"], r["promptVersion"], r["id"]) for r in read_jsonl(raw_path)}
    if args.fake:
        config = LiveAIConfig(base_url="https://fake.invalid/v1", api_key="fake-key-not-secret", model="fake-transport")
        inner: httpx.BaseTransport = make_fake_transport(_fake_responder)
    else:
        config = LiveAIConfig.resolve(env_file=args.env_file, model_override=args.model)
        inner = default_transport()
    redactor = Redactor.from_config(config, env_file=args.env_file)

    plan: list[tuple[str, str, dict[str, Any]]] = []
    ds = _datasets()
    for name, cases in ds.items():
        sel = cases[: args.limit] if args.limit else cases
        for c in sel:
            plan.append((name, PARSE_PROMPT_VERSION_V2, c))
    for c in (ds["fresh24"][: args.limit] if args.limit else ds["fresh24"]):
        plan.append(("fresh24", PARSE_PROMPT_VERSION, c))

    for dataset, pv, case in plan:
        if (dataset, pv, case["id"]) in done:
            continue
        transport = RecordingTransport(inner)
        client = httpx.Client(transport=transport, timeout=args.eval_timeout)
        agent = FacultyRequestParserAgent(
            api_base_url=config.base_url, api_key=config.api_key, model_name=config.model, prompt_version=pv, http_client=client
        )
        err = None
        try:
            agent.parse(case["text"])
        except RequestParserAgentError as exc:
            err = str(exc)
        finally:
            client.close()
        call = transport.calls[-1] if transport.calls else None
        info = classify_completion(call)
        append_jsonl(
            raw_path,
            {
                "dataset": dataset,
                "promptVersion": pv,
                "id": case["id"],
                "category": case["category"],
                "text": case["text"],
                "expected": case["expected"],
                "ranAt": call.started_at if call else utc_now(),
                "model": config.model,
                "temperature": 0.0,
                "evalTimeoutS": args.eval_timeout,
                "agentError": err,
                **info,
            },
            redactor,
        )
        print(f"[{dataset}:{pv}:{case['id']}] {info['errorType'] or 'ok'} {info['aiLatencyMs']} ms", flush=True)


def _replay(text: str, model: str, pv: str, rec: dict[str, Any] | None, policy: str) -> dict[str, Any]:
    """Run the production service on a recorded response under the 8 s production timeout."""

    err = None
    raw = None
    latency = 0.0
    if rec is not None:
        latency = rec.get("aiLatencyMs") or 0.0
        if rec.get("errorType"):
            err = f"{rec['errorType']}: {rec.get('errorMessage')}"
        elif latency > PRODUCTION_TIMEOUT_S * 1000:
            err = f"simulated production timeout ({latency:.0f} ms)"
        else:
            raw = rec.get("parsedJson")
    else:
        err = "not run"
    service = RequestParserService(agent=ReplayAgent(model, pv, raw, err), persist_runs=False, ai_policy=policy)
    t0 = time.perf_counter()
    result = service.parse_request(ParseRequestInput(text=text))
    local_ms = (time.perf_counter() - t0) * 1000.0
    skipped = any("không gọi AI" in w for w in result.warnings)
    called = not skipped
    return {
        "draft": result.search_context_draft.model_dump(mode="json", by_alias=True),
        "usedAgent": result.used_agent,
        "aiCalled": called,
        "fallback": called and not result.used_agent,
        "simulatedTimeout": bool(err and err.startswith("simulated")),
        "clarificationQuestions": result.clarification_questions,
        "warnings": result.warnings,
        "endToEndLatencyMs": round((min(latency, PRODUCTION_TIMEOUT_S * 1000) if called else 0.0) + local_ms, 1),
    }


def _aggregate(rows: list[dict[str, Any]], col: str) -> dict[str, Any]:
    n = len(rows)
    tp = sum(r[col]["tp"] for r in rows)
    fp = sum(r[col]["fp"] for r in rows)
    fn = sum(r[col]["fn"] for r in rows)
    prec = tp / (tp + fp) if tp + fp else 1.0
    rec_ = tp / (tp + fn) if tp + fn else 1.0
    out: dict[str, Any] = {
        "n": n,
        "modeAccuracy": round(sum(r[col]["modeOk"] for r in rows) / n, 4),
        "perCategoryModeAccuracy": {
            c: round(sum(r[col]["modeOk"] for r in rows if r["category"] == c) / max(1, sum(r["category"] == c for r in rows)), 4)
            for c in ("direct", "recommendation", "ambiguous")
        },
        "fieldPrecision": round(prec, 4),
        "fieldRecall": round(rec_, 4),
        "fieldF1": round(2 * prec * rec_ / (prec + rec_) if prec + rec_ else 0.0, 4),
        "exactContextRate": round(sum(r[col]["exactMatch"] for r in rows) / n, 4),
        "hallucinatedFieldRate": round(sum(r[col]["hallucinated"] for r in rows) / n, 4),
        "ambiguousWithClarifyQuestion": sum(
            1 for r in rows if r["category"] == "ambiguous" and r[col].get("predictedMode") is None and r[col].get("clarificationQuestions")
        ),
        "exactFailIds": [r["id"] for r in rows if not r[col]["exactMatch"]],
    }
    if col not in ("rule", "v2_raw"):
        out["aiCallRate"] = round(sum(r[col]["aiCalled"] for r in rows) / n, 4)
        out["fallbackRate"] = round(sum(r[col]["fallback"] for r in rows) / n, 4)
        out["fallbackAmongCalls"] = round(sum(r[col]["fallback"] for r in rows) / max(1, sum(r[col]["aiCalled"] for r in rows)), 4)
        lat = [r[col]["endToEndLatencyMs"] for r in rows]
        out["endToEndLatencyMs"] = {"mean": mean(lat), "p95": p95(lat)}
    return out


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    records = read_jsonl(args.out / "raw_runs.jsonl")
    v1_main = {r["id"]: r for r in read_jsonl(V1_OUT_DIR / "raw_runs.jsonl")}
    idx = {(r["dataset"], r["promptVersion"], r["id"]): r for r in records}
    model = next((r["model"] for r in records), "unknown")
    ds = _datasets()
    rule_svc = RequestParserService(agent=FakeRequestParserAgent(), persist_runs=False, ai_policy="gated", rule_confident_threshold=-1)

    out: dict[str, Any] = {}
    all_rows: dict[str, list[dict[str, Any]]] = {}
    for name, cases in ds.items():
        rows = []
        for c in cases:
            row: dict[str, Any] = {"id": c["id"], "category": c["category"], "text": c["text"], "expected": c["expected"]}
            rule = parse_vietnamese_request_deterministically(c["text"])
            rd = rule.draft.model_dump(mode="json", by_alias=True)
            row["ruleConfidence"] = rule.confidence
            row["rule"] = {**score_draft(c["expected"], rd), "draft": rd, "clarificationQuestions": rule.clarification_questions}
            v1rec = v1_main.get(c["id"]) if name == "main48" else idx.get((name, PARSE_PROMPT_VERSION, c["id"]))
            v2rec = idx.get((name, PARSE_PROMPT_VERSION_V2, c["id"]))
            for col, rec, pv, policy in (
                ("v1_always", v1rec, PARSE_PROMPT_VERSION, "always"),
                ("v2_always", v2rec, PARSE_PROMPT_VERSION_V2, "always"),
                ("v2_gated", v2rec, PARSE_PROMPT_VERSION_V2, "gated"),
            ):
                rep = _replay(c["text"], model, pv, rec, policy)
                row[col] = {**score_draft(c["expected"], rep["draft"]), **rep}
            raw = (v2rec or {}).get("parsedJson")
            b = None
            if raw is not None:
                try:
                    b, _ = schema_only_draft(raw)
                except ValidationError:
                    b = None
            row["v2_raw"] = {**score_draft(c["expected"], b), "draft": b, "clarificationQuestions": (raw or {}).get("clarificationQuestions") or []}
            row["v2Live"] = {k: (v2rec or {}).get(k) for k in ("errorType", "aiLatencyMs", "usage", "content", "ranAt", "cacheHit")}
            row["v1Live"] = {k: (v1rec or {}).get(k) for k in ("errorType", "aiLatencyMs", "usage")}
            rows.append(row)
        all_rows[name] = rows
        agg = {col: _aggregate(rows, col) for col in POLICIES}
        v2 = [r["v2Live"] for r in rows if r["v2Live"].get("aiLatencyMs") is not None]
        v1 = [r["v1Live"] for r in rows if r["v1Live"].get("aiLatencyMs") is not None]
        agg["aiCall"] = {
            "v1": {
                "n": len(v1),
                "mean": mean([x["aiLatencyMs"] for x in v1]),
                "p95": p95([x["aiLatencyMs"] for x in v1]),
                "completionTokensMean": mean([(x["usage"] or {}).get("completion_tokens", 0) for x in v1]),
                "overTimeout": sum(x["aiLatencyMs"] > PRODUCTION_TIMEOUT_S * 1000 for x in v1),
                "errors": sum(bool(x["errorType"]) for x in v1),
            },
            "v2": {
                "n": len(v2),
                "mean": mean([x["aiLatencyMs"] for x in v2]),
                "p95": p95([x["aiLatencyMs"] for x in v2]),
                "completionTokensMean": mean([(x["usage"] or {}).get("completion_tokens", 0) for x in v2]),
                "promptTokensMean": mean([(x["usage"] or {}).get("prompt_tokens", 0) for x in v2]),
                "overTimeout": sum(x["aiLatencyMs"] > PRODUCTION_TIMEOUT_S * 1000 for x in v2),
                "errors": sum(bool(x["errorType"]) for x in v2),
                "validJsonRate": round(sum(not x["errorType"] for x in v2) / max(1, len(v2)), 4),
                "cacheHits": sum(bool(x["cacheHit"]) for x in v2),
            },
        }
        out[name] = agg

    fresh_hash = sha256_text(FRESH_PATH.read_text(encoding="utf-8"))
    summary = {
        "task": "FINAL-01 improvement round (v2) — live Faculty AI",
        "generatedAt": utc_now(),
        "model": model,
        "upstreamModel": next((r.get("upstreamModel") for r in records if r.get("upstreamModel")), None),
        "promptVersions": {"v1": PARSE_PROMPT_VERSION, "v2": PARSE_PROMPT_VERSION_V2},
        "systemPromptSha256": {"v1": sha256_text(SYSTEM_PROMPT), "v2": sha256_text(SYSTEM_PROMPT_V2)},
        "ruleConfidentThreshold": RULE_CONFIDENT_THRESHOLD,
        "productionTimeoutS": PRODUCTION_TIMEOUT_S,
        "freshDataset": {
            "path": str(FRESH_PATH.relative_to(REPO_ROOT)),
            "createdAt": FRESH_CREATED_AT,
            "sha256AtCreation": FRESH_SHA256_AT_CREATION,
            "sha256Now": fresh_hash,
            "unchangedSinceCreation": fresh_hash == FRESH_SHA256_AT_CREATION,
        },
        "callsRecorded": len(records),
        "firstRunAt": min((r["ranAt"] for r in records), default=None),
        "lastRunAt": max((r["ranAt"] for r in records), default=None),
        "codeFingerprint": files_fingerprint(
            [
                BACKEND_ROOT / "app/features/request_parser/prompts.py",
                BACKEND_ROOT / "app/features/request_parser/algorithm.py",
                BACKEND_ROOT / "app/features/request_parser/service.py",
                BACKEND_ROOT / "app/features/request_parser/provider.py",
            ],
            REPO_ROOT,
        ),
        "results": out,
    }
    return {"summary": summary, "cases": all_rows}


def _pct(v: Any) -> str:
    return "—" if v is None else f"{v * 100:.1f}%"


def _ms(v: Any) -> str:
    return "—" if v is None else f"{v:,.0f} ms"


def render_report(bundle: dict[str, Any], analysis: str = "") -> str:
    s = bundle["summary"]
    R = s["results"]

    def table(name: str) -> str:
        r = R[name]
        head = "| Metric | " + " | ".join(POLICY_LABELS[p] for p in POLICIES) + " |\n| :--- |" + " :---: |" * len(POLICIES)
        lines = [head]

        def line(label: str, fn) -> None:
            lines.append(f"| {label} | " + " | ".join(fn(r[p]) for p in POLICIES) + " |")

        line("Exact-context", lambda c: _pct(c["exactContextRate"]))
        line("Mode accuracy", lambda c: _pct(c["modeAccuracy"]))
        for cat in ("direct", "recommendation", "ambiguous"):
            line(f"— mode nhóm `{cat}`", lambda c, cat=cat: _pct(c["perCategoryModeAccuracy"][cat]))
        line("Field F1", lambda c: _pct(c["fieldF1"]))
        line("Hallucinated-field", lambda c: _pct(c["hallucinatedFieldRate"]))
        line("Câu mơ hồ được hỏi lại (null + câu hỏi)", lambda c: str(c["ambiguousWithClarifyQuestion"]))
        line("Tỷ lệ request có gọi AI", lambda c: _pct(c.get("aiCallRate")) if "aiCallRate" in c else "0%")
        line("Fallback (trên tổng request)", lambda c: _pct(c.get("fallbackRate")))
        line("Latency đầu-cuối mean", lambda c: _ms((c.get("endToEndLatencyMs") or {}).get("mean")) if "endToEndLatencyMs" in c else "< 2 ms")
        line("Latency đầu-cuối P95", lambda c: _ms((c.get("endToEndLatencyMs") or {}).get("p95")) if "endToEndLatencyMs" in c else "< 3 ms")
        return "\n".join(lines)

    def ai_table(name: str) -> str:
        a = R[name]["aiCall"]
        return (
            "| Prompt | Số lượt | Mean | P95 | Completion token TB | Vượt 8 s | Lỗi |\n| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n"
            f"| `final01-parse-v1` | {a['v1']['n']} | {_ms(a['v1']['mean'])} | {_ms(a['v1']['p95'])} | {a['v1']['completionTokensMean']} | {a['v1']['overTimeout']} | {a['v1']['errors']} |\n"
            f"| `final01-parse-v2` | {a['v2']['n']} | {_ms(a['v2']['mean'])} | {_ms(a['v2']['p95'])} | {a['v2']['completionTokensMean']} | {a['v2']['overTimeout']} | {a['v2']['errors']} |"
        )

    fr = s["freshDataset"]
    main, fresh = R["main48"], R["fresh24"]
    return f"""# FINAL-01 — Vòng cải thiện v2 (Faculty AI thật)

- **Model:** `{s['model']}` (gateway định tuyến tới `{s['upstreamModel']}`), `temperature=0`, cache gateway tắt
- **Prompt:** `final01-parse-v1` (cũ) và `final01-parse-v2` (mới: output chỉ gồm trường có giá trị, `max_tokens=220`, quy ước nhãn rõ ràng, 4 ví dụ few-shot tự viết, không lấy từ bộ đánh giá)
- **Timeout production:** {s['productionTimeoutS']:.0f} s (không đổi). Ngưỡng gọi AI: rule confidence < {s['ruleConfidentThreshold']:.2f}. Ngưỡng này cố định theo các nhánh của bảng quyết định, không tune.
- **Thời điểm chạy (UTC):** {s['firstRunAt']} → {s['lastRunAt']} · {s['callsRecorded']} lượt gọi live
- **Kết quả v1 trước đó không bị ghi đè:** `../live-faculty-ai/`

## 1. Thay đổi đã làm

1. **Chỉ gọi AI khi rule parser kém tự tin** (`AI_PARSER_POLICY=gated`). Câu rõ ràng (confidence ≥ 0.80) được trả ngay bằng rule parser và không tốn lượt gọi.
2. **Prompt v2 + few-shot cho câu mơ hồ.** Ghi rõ khi nào phải trả `mode = null` kèm câu hỏi làm rõ, cùng các quy ước nhãn ("trung tâm" → `all`, "gần đây" → 2 km, phủ định cả vị/thành phần, giữ `query` khi `mode = null`).
3. **Merge rule-first + guardrail ép hỏi lại** (`merge_agent_with_rule_v2`):
   - Trường số/khu vực/giờ lấy từ rule khi rule tìm được; AI chỉ điền chỗ trống.
   - `query` lấy bản AI khi bản đó cụ thể hơn.
   - G1: recommendation phải có bằng chứng (nhóm món, khẩu vị, dịp ăn, lời hỏi gợi ý, hoặc "chưa có ưu tiên").
   - G2: câu "A hay B" / "A hoặc gợi ý khác" luôn chuyển sang hỏi lại.
   - G3: direct mà không có món thì hỏi lại.
4. **Schema gọn, `max_tokens` thấp, `temperature = 0`.**
5. Sửa lỗi: lỗi validate schema từ AI giờ cũng fallback về rule, thay vì có thể gây HTTP 500.

## 2. Bộ 48 câu cũ (lạc quan: v2 được thiết kế sau khi xem lỗi v1 trên bộ này)

{table('main48')}

## 3. Bộ 24 câu mới (kiểm tra không overfit, viết trước khi gọi v2)

`{fr['path']}`: tạo lúc {fr['createdAt']}, SHA-256 `{fr['sha256AtCreation'][:16]}…`. Nội dung **{'không đổi' if fr['unchangedSinceCreation'] else 'ĐÃ ĐỔI'}** kể từ khi tạo. Nhãn theo cùng quy ước với bộ 48 câu và không được sửa sau khi xem output.

{table('fresh24')}

## 4. Latency một lượt gọi AI (v1 so với v2)

Bộ 48 câu:

{ai_table('main48')}

Bộ 24 câu mới:

{ai_table('fresh24')}

{analysis}## Phụ lục: tái lập

- `raw_runs.jsonl`: mọi lượt gọi live của vòng này (đã xoá secret, không lưu header). `summary.json`: metric và chấm điểm từng câu cho cả 5 cột.
- Tính lại không gọi API: `cd backend && python -m app.features.request_parser.evaluation.live_faculty_eval_v2 --report-only`.
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file")
    ap.add_argument("--model")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--eval-timeout", type=float, default=90.0)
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
    for name, agg in bundle["summary"]["results"].items():
        for p in POLICIES:
            c = agg[p]
            print(f"{name:8s} {p:10s} exact={c['exactContextRate']:.3f} mode={c['modeAccuracy']:.3f} F1={c['fieldF1']:.3f} "
                  f"aiCall={c.get('aiCallRate', 0)} fb={c.get('fallbackRate', '-')} lat={c.get('endToEndLatencyMs')}")


if __name__ == "__main__":
    main()
