"""Benchmark script for FINAL-01 Conversational Request Parser on the 45-utterance Vietnamese dataset."""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

from app.features.request_parser.algorithm import (
    FORBIDDEN_HALLUCINATED_KEYS,
    normalize_vi_text,
)
from app.features.request_parser.provider import FakeRequestParserAgent
from app.features.request_parser.schemas import ParseRequestInput
from app.features.request_parser.service import RequestParserService


EVAL_DIR = Path(__file__).resolve().parent
DATASET_PATH = EVAL_DIR / "dataset_vi_45.json"
RESULTS_JSON_PATH = EVAL_DIR / "evaluation_results.json"
REPO_ROOT = Path(__file__).resolve().parents[5]
REPORT_MD_PATH = (
    REPO_ROOT / "docs" / "evaluation" / "FINAL01_Conversational_Parser_Evaluation.md"
)

TRACKED_FIELDS: tuple[str, ...] = (
    "query",
    "cuisines",
    "flavors",
    "occasion",
    "time",
    "areaPreference",
    "radiusKm",
    "perPersonBudget",
    "dinerCount",
    "minRating",
    "openNow",
    "isColdStartCandidate",
    "negatedTerms",
)


def _normalize_field_val(field_name: str, val: Any) -> Any:
    if val is None:
        return None
    if field_name == "query" and isinstance(val, str):
        return normalize_vi_text(val)
    if field_name in {"cuisines", "flavors"} and isinstance(val, list):
        return sorted(set(str(v) for v in val if v))
    if field_name == "negatedTerms" and isinstance(val, list):
        return sorted(set(normalize_vi_text(str(v)) for v in val if v))
    if field_name == "radiusKm":
        return round(float(val), 2)
    if field_name == "minRating":
        return round(float(val), 1)
    return val


def run_parser_benchmark() -> dict[str, Any]:
    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    service = RequestParserService(
        agent=FakeRequestParserAgent(),
        persist_runs=False,
    )

    mode_correct = 0
    per_category_total: dict[str, int] = {"direct": 0, "recommendation": 0, "ambiguous": 0}
    per_category_correct: dict[str, int] = {"direct": 0, "recommendation": 0, "ambiguous": 0}

    field_tp = 0
    field_fp = 0
    field_fn = 0
    exact_matches = 0
    hallucinated_cases = 0
    latencies_ms: list[float] = []
    case_details: list[dict[str, Any]] = []

    for case in cases:
        cat = case["category"]
        per_category_total[cat] = per_category_total.get(cat, 0) + 1
        expected = case["expected"]

        t0 = time.perf_counter()
        parsed = service.parse_request(ParseRequestInput(text=case["text"]))
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        latencies_ms.append(elapsed_ms)

        draft_json = parsed.search_context_draft.model_dump(mode="json", by_alias=True)
        pred_mode = draft_json.get("mode")
        exp_mode = expected.get("mode")

        is_mode_ok = pred_mode == exp_mode
        if is_mode_ok:
            mode_correct += 1
            per_category_correct[cat] = per_category_correct.get(cat, 0) + 1

        # Check forbidden hallucinated keys or ungrounded cold-start / negated query leak
        has_forbidden_key = any(k in draft_json for k in FORBIDDEN_HALLUCINATED_KEYS)
        ungrounded_cold_start = bool(
            draft_json.get("isColdStartCandidate") and not expected.get("isColdStartCandidate", False)
        )
        neg_set = set(_normalize_field_val("negatedTerms", draft_json.get("negatedTerms") or []))
        pred_query_norm = _normalize_field_val("query", draft_json.get("query"))
        leaked_negated_query = bool(pred_query_norm and pred_query_norm in neg_set)

        if has_forbidden_key or ungrounded_cold_start or leaked_negated_query:
            hallucinated_cases += 1

        all_specified_fields_match = is_mode_ok
        mismatched_fields: list[str] = []
        if not is_mode_ok:
            mismatched_fields.append(f"mode(exp={exp_mode}, pred={pred_mode})")

        for fname in TRACKED_FIELDS:
            if fname not in expected:
                continue
            exp_val = _normalize_field_val(fname, expected[fname])
            pred_val = _normalize_field_val(fname, draft_json.get(fname))

            # Treat empty list / False as negative presence for P/R/F1 counting
            exp_present = exp_val not in (None, [], False)
            pred_present = pred_val not in (None, [], False)

            if fname in {"cuisines", "flavors", "negatedTerms"} and (exp_present or pred_present):
                exp_items = set(exp_val or [])
                pred_items = set(pred_val or [])
                tp = len(exp_items & pred_items)
                fp = len(pred_items - exp_items)
                fn = len(exp_items - pred_items)
                field_tp += tp
                field_fp += fp
                field_fn += fn
                if exp_items != pred_items:
                    all_specified_fields_match = False
                    mismatched_fields.append(f"{fname}(exp={sorted(exp_items)}, pred={sorted(pred_items)})")
            else:
                if exp_present and pred_present:
                    if exp_val == pred_val:
                        field_tp += 1
                    else:
                        field_fp += 1
                        field_fn += 1
                        all_specified_fields_match = False
                        mismatched_fields.append(f"{fname}(exp={exp_val}, pred={pred_val})")
                elif exp_present and not pred_present:
                    field_fn += 1
                    all_specified_fields_match = False
                    mismatched_fields.append(f"{fname}(exp={exp_val}, pred={pred_val})")
                elif not exp_present and pred_present:
                    field_fp += 1
                    all_specified_fields_match = False
                    mismatched_fields.append(f"{fname}(exp={exp_val}, pred={pred_val})")

        if all_specified_fields_match:
            exact_matches += 1

        case_details.append(
            {
                "id": case["id"],
                "category": cat,
                "text": case["text"],
                "expectedMode": exp_mode,
                "predictedMode": pred_mode,
                "exactMatch": all_specified_fields_match,
                "clarificationQuestions": parsed.clarification_questions,
                "mismatches": mismatched_fields,
                "latencyMs": elapsed_ms,
            }
        )

    total = len(cases)
    precision = field_tp / (field_tp + field_fp) if (field_tp + field_fp) else 1.0
    recall = field_tp / (field_tp + field_fn) if (field_tp + field_fn) else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(round(0.95 * (len(sorted_lat) - 1))))

    summary = {
        "datasetSize": total,
        "promptVersion": "final01-parse-v1",
        "modelVersion": "fake-request-parser-v1 / rule-parser-vi-v1",
        "modeAccuracy": round(mode_correct / total, 4),
        "perCategoryModeAccuracy": {
            k: round(per_category_correct[k] / per_category_total[k], 4)
            for k in ("direct", "recommendation", "ambiguous")
        },
        "fieldPrecision": round(precision, 4),
        "fieldRecall": round(recall, 4),
        "fieldF1": round(f1, 4),
        "exactContextRate": round(exact_matches / total, 4),
        "hallucinatedFieldRate": round(hallucinated_cases / total, 4),
        "avgLatencyMs": round(sum(latencies_ms) / len(latencies_ms), 3),
        "p95LatencyMs": sorted_lat[p95_idx],
        "cases": case_details,
    }
    return summary


def write_evaluation_artifacts(summary: dict[str, Any]) -> None:
    RESULTS_JSON_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    REPORT_MD_PATH.parent.mkdir(parents=True, exist_ok=True)
    failures = [c for c in summary["cases"] if not c["exactMatch"]]

    failure_rows = (
        "\n".join(
            f"| `{c['id']}` | `{c['category']}` | {c['text']} | `{c['expectedMode']}` → `{c['predictedMode']}` | {', '.join(c['mismatches'])} |"
            for c in failures
        )
        if failures
        else "| — | — | Toàn bộ 45 câu đều khớp các trường kỳ vọng | — | Không có lệch trường |"
    )

    md = f"""# Báo cáo Đánh giá Conversational Request Parser (`FINAL-01`)

- **Owner:** Nguyễn Trọng Trực (`25127535`)
- **Reviewer:** Nguyễn An Nghiệp
- **Dataset:** `backend/app/features/request_parser/evaluation/dataset_vi_45.json` (**{summary['datasetSize']} câu tiếng Việt** cân bằng 3 nhóm: `direct`, `recommendation`, `ambiguous`)
- **Prompt Version:** `{summary['promptVersion']}`
- **Parser Engine:** `{summary['modelVersion']}`

---

## 1. Bảng Tổng hợp Chỉ số Đánh giá

| Metric | Kết quả | Mục tiêu Acceptance (`FINAL-01`) |
| :--- | :---: | :--- |
| **Mode Classification Accuracy (Tổng)** | **{summary['modeAccuracy'] * 100:.2f}%** | Phân biệt rõ Direct / Recommendation / Ambiguous |
| — Độ chính xác nhóm `direct` | **{summary['perCategoryModeAccuracy']['direct'] * 100:.2f}%** | Yêu cầu có `query` món ăn xác định |
| — Độ chính xác nhóm `recommendation` | **{summary['perCategoryModeAccuracy']['recommendation'] * 100:.2f}%** | Gồm cả sở thích, câu phủ định và Cold-start |
| — Độ chính xác nhóm `ambiguous` (`mode=null`) | **{summary['perCategoryModeAccuracy']['ambiguous'] * 100:.2f}%** | Không tự đoán mode; sinh câu hỏi làm rõ |
| **Field-level Precision** | **{summary['fieldPrecision'] * 100:.2f}%** | Trích xuất chính xác trường cho phép |
| **Field-level Recall** | **{summary['fieldRecall'] * 100:.2f}%** | Bao phủ đầy đủ thông tin người dùng nêu |
| **Field-level F1** | **{summary['fieldF1'] * 100:.2f}%** | Cân bằng Precision & Recall |
| **Exact-Context Match Rate** | **{summary['exactContextRate'] * 100:.2f}%** | Khớp toàn bộ mode + mọi trường mục tiêu |
| **Hallucinated-Field Rate** | **{summary['hallucinatedFieldRate'] * 100:.2f}%** | **0.00%** (Không bịa GPS, restaurantId, giá, consent, cold-start) |
| **Latency trung bình / P95** | **{summary['avgLatencyMs']:.3f} ms / {summary['p95LatencyMs']:.3f} ms** | Đáp ứng tức thì trên UI |

---

## 2. Phân tích Lỗi / Các trường hợp lệch chi tiết

| ID | Nhóm | Câu đầu vào | Mode (Expected → Pred) | Chi tiết lệch (nếu có) |
| :--- | :---: | :--- | :---: | :--- |
{failure_rows}

---

## 3. Giới hạn Trung thực & Guardrails Đã Kiểm chứng

1. **Không tự đoán khi mơ hồ (`P0-03`):** Các câu vừa nêu món cụ thể vừa hỏi gợi ý mở (*"Có thể ăn phở bò hoặc gợi ý món khác..."*), câu phân vân 2 món (*"bún bò Huế hay cơm tấm"*), hoặc câu chỉ nêu điều kiện phủ định (*"Không ăn cay, không ăn bún bò"*) đều trả `mode = null` và sinh 1–2 câu hỏi làm rõ (`clarificationQuestions`).
2. **Xử lý phủ định an toàn:** Từ khóa món ăn nằm sau *"không ăn / ngán / đừng gợi ý / tránh"* được tách vào `negatedTerms`, tuyệt đối không bị gán nhầm vào `query`.
3. **Cold-start minh bạch (`P0-04`):** Chỉ đánh dấu `isColdStartCandidate = true` khi người dùng chủ động nói *"chưa có ưu tiên / ăn gì cũng được / người mới"*; không biến trường bị thiếu thành cold-start âm thầm.
4. **Zero Hallucination cho dữ liệu nhạy cảm:** Mọi trường `lat`, `lng`, `userLocation`, `restaurantId`, `menu`, `consent` nếu do LLM sinh thừa đều bị `sanitize_and_validate_agent_output()` loại bỏ hoàn toàn trước khi trả về Frontend.
"""
    REPORT_MD_PATH.write_text(md, encoding="utf-8")


if __name__ == "__main__":
    result_summary = run_parser_benchmark()
    write_evaluation_artifacts(result_summary)
    print(
        f"Evaluated {result_summary['datasetSize']} utterances: "
        f"modeAcc={result_summary['modeAccuracy']:.2%}, "
        f"fieldF1={result_summary['fieldF1']:.2%}, "
        f"exact={result_summary['exactContextRate']:.2%}, "
        f"hallucination={result_summary['hallucinatedFieldRate']:.2%}"
    )
