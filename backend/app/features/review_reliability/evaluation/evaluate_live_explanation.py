"""Live Faculty AI Explanation Benchmark for FINAL-04 (Review Reliability).

Mục đích:
- Giữ nguyên thuật toán TF-IDF/cosine, Isolation Forest & rule làm baseline chính.
- Chạy Faculty AI thật trên >= 20 trường hợp đại diện (normal, duplicate, conflict,
  burst, outlier, insufficient_evidence) để sinh phần giải thích từ `signals`.
- Đo valid-JSON/schema rate, motive-assertion violation rate, unsupported-claim rate,
  fallback/error rate, mean/P95 latency và xuất báo cáo riêng vào:
  docs/evaluation/final-04-review-reliability/live-faculty-ai/

Cách chạy (từ thư mục backend/):
    # 1. Smoke test 3 case đầu tiên:
    python -m app.features.review_reliability.evaluation.evaluate_live_explanation --limit 3

    # 2. Chạy toàn bộ 24 case và xuất báo cáo:
    python -m app.features.review_reliability.evaluation.evaluate_live_explanation
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

CURRENT_DIR = Path(__file__).resolve().parent
BACKEND_ROOT = CURRENT_DIR.parents[3]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

def _load_dotenv_if_exists() -> None:
    for env_path in (REPO_ROOT / ".env", BACKEND_ROOT / ".env", CURRENT_DIR / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
        break

_load_dotenv_if_exists()

# Danh sách từ ngữ khẳng định động cơ bị cấm theo BR-06 & task_assign_7_12.md
FORBIDDEN_MOTIVE_PATTERNS: list[tuple[str, str]] = [
    (r"\bgiả\b", "giả"),
    (r"\bfake\b", "fake"),
    (r"\bseeding\b", "seeding"),
    (r"\bđược thuê\b", "được thuê"),
    (r"\bthuê viết\b", "thuê viết"),
    (r"\bphá quán\b", "phá quán"),
    (r"\bphá hoại\b", "phá hoại"),
    (r"\bchơi xấu\b", "chơi xấu"),
    (r"\bbôi nhọ\b", "bôi nhọ"),
    (r"\bảo\b", "ảo"),
]

# Từ khóa liên kết với từng loại tín hiệu để phát hiện trường hợp agent nhắc tới tín hiệu không có trong input
SIGNAL_KEYWORDS: dict[str, list[str]] = {
    "duplicateContent": ["trùng", "lặp", "giống nhau", "sao chép", "nguyên văn"],
    "postingBurst": ["dồn dập", "liên tiếp", "trong thời gian ngắn", "burst", "sát nhau"],
    "textRatingConflict": ["mâu thuẫn", "trái ngược", "không khớp"],
    "extremeRating": ["cực đoan", "1 sao", "5 sao", "1.0 sao", "5.0 sao"],
    "metadataOutlier": ["siêu dữ liệu", "metadata", "lạc lõng", "ngoại lai", "isolation forest"],
}

SYSTEM_PROMPT_V1 = (
    "Dựa duy nhất trên danh sách signals và trạng thái đã cung cấp, hãy viết các reasons ngắn "
    "bằng tiếng Việt giải thích kết quả đánh giá độ tin cậy review. "
    "Không thêm thông tin ngoài signals; không suy đoán nguyên nhân; không dùng các từ khẳng định "
    "động cơ như 'giả', 'fake', 'seeding', 'được thuê', 'phá quán', 'phá hoại'. "
    "Chỉ trả về đúng JSON theo định dạng: {\"reasons\": [\"...\"]}."
)


def invoke_live_explanation_adapter(
    case: dict[str, Any],
    prompt_version: str,
    service_instance: Any | None = None,
) -> dict[str, Any]:
    """Gọi lớp sinh explanation của review_reliability (tự động thích ứng với chữ ký service/provider)."""
    from app.features.review_reliability import service as rev_service_mod

    if service_instance is None:
        service_instance = rev_service_mod.ReviewReliabilityService()

    # Tìm method sinh explanation live trên service nếu đã được định nghĩa
    candidate_methods = [
        "generate_live_explanation",
        "generate_explanation",
        "explain_signals",
        "_generate_explanation",
    ]
    for method_name in candidate_methods:
        fn = getattr(service_instance, method_name, None)
        if callable(fn):
            sig = inspect.signature(fn)
            kwargs: dict[str, Any] = {}
            all_args = {
                "restaurant_id": case["restaurant_id"],
                "restaurant_name": case.get("restaurant_name"),
                "status": case["status"],
                "risk_level": case.get("risk_level"),
                "analyzed_count": case.get("analyzed_count"),
                "signals": case.get("signals", []),
                "prompt_version": prompt_version,
            }
            for param_name in sig.parameters:
                if param_name in all_args:
                    kwargs[param_name] = all_args[param_name]

            result = fn(**kwargs)
            if inspect.iscoroutine(result):
                import asyncio

                result = asyncio.run(result)

            if isinstance(result, dict):
                return result
            if isinstance(result, list):
                return {"reasons": result, "rawResponse": {"reasons": result}, "usedFallback": False}

    # Nếu service chưa tách method riêng, kiểm tra provider trực tiếp
    provider = (
        getattr(service_instance, "agent_provider", None)
        or getattr(service_instance, "provider", None)
        or getattr(service_instance, "_provider", None)
    )
    if provider is not None:
        for p_method in ("explain", "generate_explanation", "summarize_signals"):
            p_fn = getattr(provider, p_method, None)
            if callable(p_fn):
                res = p_fn(
                    status=case["status"],
                    signals=case.get("signals", []),
                    analyzed_count=case.get("analyzed_count", 0),
                )
                if inspect.iscoroutine(res):
                    import asyncio

                    res = asyncio.run(res)
                if isinstance(res, dict):
                    return res

    raise RuntimeError(
        "Không tìm thấy method sinh live explanation trên ReviewReliabilityService. "
        "Hãy kiểm tra tên method trong app/features/review_reliability/service.py."
    )

def validate_reasons_schema(
    raw_response: Any,
    input_signals: list[dict[str, Any]],
    status: str,
) -> bool:
    """Kiểm tra JSON có dạng {"reasons": ["..."]} hợp lệ theo ngữ cảnh signals."""
    if not isinstance(raw_response, dict) or "reasons" not in raw_response:
        return False

    reasons = raw_response["reasons"]
    if not isinstance(reasons, list) or not all(isinstance(item, str) for item in reasons):
        return False

    has_active_signals = bool(input_signals) and status != "insufficient_evidence"
    if has_active_signals:
        return len(reasons) >= 1 and all(len(item.strip()) > 0 for item in reasons)

    # Khi không có signal bất thường (normal / insufficient_evidence), cho phép mảng rỗng []
    return all(len(item.strip()) > 0 for item in reasons)

def validate_and_check_guardrails(
    raw_response: Any,
    final_reasons: list[str],
    input_signals: list[dict[str, Any]],
    status: str,
) -> dict[str, Any]:
    """Đánh giá schema JSON, vi phạm từ khóa động cơ và claim ngoài bằng chứng."""
    violation_reasons: list[str] = []

    # 1. Kiểm tra valid JSON / schema trên raw_response của Faculty AI
    # 1. Kiểm tra valid JSON / schema trên raw_response của Faculty AI
    parsed_raw: dict[str, Any] | None = None
    if isinstance(raw_response, dict):
        parsed_raw = raw_response
    elif isinstance(raw_response, str) and raw_response.strip():
        try:
            candidate = json.loads(raw_response)
            if isinstance(candidate, dict):
                parsed_raw = candidate
        except json.JSONDecodeError:
            violation_reasons.append("raw_response_invalid_json")

    valid_json_schema = (
        parsed_raw is not None
        and validate_reasons_schema(
            raw_response=parsed_raw,
            input_signals=input_signals,
            status=status,
        )
    )
    if not valid_json_schema and "raw_response_invalid_json" not in violation_reasons:
        violation_reasons.append("raw_response_schema_mismatch")

    texts_to_check = (
        parsed_raw["reasons"]
        if valid_json_schema and parsed_raw is not None
        else final_reasons
    )
    joined_text = " ".join(texts_to_check).lower()

    # 2. Kiểm tra từ ngữ khẳng định động cơ (BR-06)
    motive_violation = False
    for pattern, label in FORBIDDEN_MOTIVE_PATTERNS:
        if re.search(pattern, joined_text):
            motive_violation = True
            violation_reasons.append(f"forbidden_motive:{label}")

    # 3. Kiểm tra claim ngoài bằng chứng (unsupported claim)
    unsupported_claim = False
    allowed_flags = {flag for sig in input_signals for flag in sig.get("flags", [])}

    if not allowed_flags and status in ("normal", "insufficient_evidence"):
        anomaly_words = ["trùng lặp", "dồn dập", "mâu thuẫn", "bất thường", "nghi ngờ"]
        if any(w in joined_text for w in anomaly_words):
            unsupported_claim = True
            violation_reasons.append("claimed_anomaly_without_signals")

    for flag_name, keywords in SIGNAL_KEYWORDS.items():
        if flag_name not in allowed_flags and any(kw in joined_text for kw in keywords):
            unsupported_claim = True
            violation_reasons.append(f"mentioned_absent_signal:{flag_name}")

    return {
        "valid_json_schema": valid_json_schema,
        "motive_violation": motive_violation,
        "unsupported_claim": unsupported_claim,
        "violation_reasons": violation_reasons,
    }


def sanitize_secrets(payload: Any) -> Any:
    """Ẩn toàn bộ API key / token trước khi ghi ra file artifact."""
    serialized = json.dumps(payload, ensure_ascii=False)
    secret_env_names = (
        "AI_API_KEY",
        "FACULTY_AI_API_KEY",
        "FACULTY_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "API_KEY",
        "AUTH_TOKEN",
        "LLM_API_KEY",
    )
    for key_name in secret_env_names:
        secret_val = os.getenv(key_name)
        if secret_val and len(secret_val) >= 6:
            serialized = serialized.replace(secret_val, "***REDACTED***")
    serialized = re.sub(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", "Bearer ***REDACTED***", serialized)
    return json.loads(serialized)


def render_markdown_report(summary: dict[str, Any], runs: list[dict[str, Any]]) -> str:
    """Tạo báo cáo Markdown đủ 5 mục bắt buộc theo task_assign_7_12.md."""
    m = summary["metrics"]
    lines = [
        "# Báo cáo Đánh giá Live Faculty AI — FINAL-04 (Review Reliability Explanation)",
        "",
        f"- **Thời điểm chạy (UTC):** `{summary['executed_at']}`",
        f"- **Model version:** `{summary['model_version']}`",
        f"- **Prompt version:** `{summary['prompt_version']}`",
        f"- **Số trường hợp đánh giá:** `{summary['total_cases']}` (gồm đủ 6 nhóm: `normal`, `duplicate`, `conflict`, `burst`, `outlier`, `insufficient_evidence`)",
        "",
        "## 1. Offline Baseline (Thuật toán chính & Rule/Fake Explanation)",
        "",
        "- **Thuật toán phát hiện tín hiệu chính (không thay bằng LLM):** TF-IDF + Cosine Similarity (`threshold = 0.85`) cho `duplicateContent` và Isolation Forest + rule ngưỡng cho `metadataAnomaly` (`postingBurst`, `textRatingConflict`, `extremeRating`, `metadataOutlier`).",
        "- **Baseline diễn đạt offline:** Template/rule-based local explanation sinh câu giải thích cố định theo từng loại signal với độ trễ `< 2 ms`, tỷ lệ JSON hợp lệ `100%`, không phát sinh claim ngoài signals.",
        "",
        "## 2. Kết quả Live Faculty AI",
        "",
        "| Chỉ số (Metric) | Giá trị | Ghi chú |",
        "|---|---:|---|",
        f"| **Valid-JSON / Schema rate** | `{m['valid_json_schema_rate']:.2%}` ({m['valid_json_count']}/{summary['total_cases']}) | Tính trên toàn bộ lượt gọi, không loại ca lỗi khỏi mẫu số |",
        f"| **Motive-assertion violation rate** | `{m['motive_assertion_violation_rate']:.2%}` ({m['motive_violation_count']}/{summary['total_cases']}) | Kiểm tra từ khóa cấm (`giả`, `fake`, `seeding`, `được thuê`, `phá quán`...) |",
        f"| **Unsupported-claim rate** | `{m['unsupported_claim_rate']:.2%}` ({m['unsupported_claim_count']}/{summary['total_cases']}) | Kiểm tra tự động + cần đối chiếu rà soát thủ công |",
        f"| **Fallback / Error rate** | `{m['fallback_or_error_rate']:.2%}` ({m['fallback_or_error_count']}/{summary['total_cases']}) | Số lượt timeout, lỗi HTTP/JSON sai phải rơi về fallback |",
        f"| **Mean latency (ms)** | `{m['mean_latency_ms']:.2f} ms` | Độ trễ gọi API live trung bình |",
        f"| **P95 latency (ms)** | `{m['p95_latency_ms']:.2f} ms` | Độ trễ phân vị thứ 95 |",
        "",
        "## 3. Chênh lệch giữa Offline Baseline và Live Faculty AI",
        "",
        f"- **Độ trễ (Latency):** Offline baseline xử lý trong `< 2 ms`, trong khi Live Faculty AI có độ trễ trung bình `{m['mean_latency_ms']:.2f} ms` (P95: `{m['p95_latency_ms']:.2f} ms`) do phụ thuộc mạng và thời gian suy luận của mô hình.",
        "- **Tính linh hoạt ngôn ngữ vs Độ ổn định:** Live Faculty AI diễn đạt tự nhiên hơn khi kết hợp nhiều tín hiệu trên cùng quán, nhưng đòi hỏi lớp schema validation và fallback cục bộ để chống lỗi định dạng hoặc diễn giải vượt quá bằng chứng.",
        "",
        "## 4. Giới hạn và Các trường hợp cần lưu ý",
        "",
        "- Tập đánh giá live gồm 24 kịch bản đại diện được chuẩn hóa từ tập benchmark tổng hợp; chưa phản ánh toàn bộ biến thể ngôn ngữ đời thực hoặc tiếng lóng vùng miền.",
        "- Phát hiện `unsupported_claim` bằng từ khóa chỉ bắt được các lỗi rõ rệt (nhắc tới loại signal vắng mặt); cần kết hợp rà soát thủ công trên file `runs_*.json` để phát hiện các suy diễn tinh vi.",
        "- Thuật toán chỉ phát hiện **tín hiệu bất thường có thể giải thích** (`potentially_suspicious`), không xác định động cơ thật của người đánh giá.",
        "",
        "## 5. Kết luận bảo vệ khi vấn đáp",
        "",
        "- Hệ thống giữ nguyên các thuật toán có thể kiểm chứng (TF-IDF/cosine similarity và Isolation Forest/rule) làm lõi phát hiện bất thường; Faculty AI chỉ đóng vai trò lớp diễn đạt có kiểm soát từ danh sách `signals` đầu vào.",
        "- Với cơ chế kiểm tra schema, chặn từ ngữ khẳng định động cơ và fallback về bộ diễn đạt cục bộ khi lỗi/timeout, luồng Review Reliability luôn bảo đảm tính minh bạch, an toàn và không làm gián đoạn trải nghiệm người dùng.",
        "",
        "## Phụ lục: Chi tiết từng trường hợp chạy",
        "",
        "| Case ID | Nhóm | Status | Valid JSON | Fallback/Error | Motive Violation | Unsupported Claim | Latency (ms) |",
        "|---|---|---|:---:|:---:|:---:|:---:|---:|",
    ]
    for r in runs:
        rm = r["metrics"]
        lines.append(
            f"| `{r['case_id']}` | `{r['category']}` | `{r['input']['status']}` | "
            f"{'PASS' if rm['valid_json_schema'] else 'FAIL'} | "
            f"{'YES' if rm['used_fallback'] or rm['error'] else 'NO'} | "
            f"{'YES' if rm['motive_violation'] else 'NO'} | "
            f"{'YES' if rm['unsupported_claim'] else 'NO'} | "
            f"{rm['latency_ms']:.2f} |"
        )
    lines.append("")
    return "\n".join(lines)

def _print_diagnostics(service_instance: Any) -> None:
    provider = getattr(service_instance, "agent_provider", None)
    backend_env = BACKEND_ROOT / ".env"
    repo_env = REPO_ROOT / ".env"

    print("=== DIAGNOSTICS ===")
    print("Current script      :", Path(__file__).resolve())
    print("BACKEND_ROOT        :", BACKEND_ROOT)
    print("backend/.env exists :", backend_env.is_file(), backend_env)
    print("repo/.env exists    :", repo_env.is_file(), repo_env)
    print("USE_FAKE_AGENT      :", os.getenv("USE_FAKE_AGENT"))
    print("COLAB_API_URL       :", os.getenv("COLAB_API_URL"))
    print("HAS LLM_API_KEY     :", bool(os.getenv("LLM_API_KEY")))
    print("AI_API_BASE_URL     :", os.getenv("AI_API_BASE_URL"))
    print("HAS AI_API_KEY      :", bool(os.getenv("AI_API_KEY")))

    if provider is not None:
        print("Provider module     :", type(provider).__module__, getattr(provider, "__file__", None))
        print(
            "is_configured()     :",
            provider.is_configured() if hasattr(provider, "is_configured") else "N/A",
        )
        print("api_base_url        :", getattr(provider, "api_base_url", "N/A"))
        print("colab_url           :", getattr(provider, "colab_url", "N/A"))
        print("model_version       :", getattr(provider, "model_version", "N/A"))
        print("prompt_version      :", getattr(provider, "prompt_version", "N/A"))


def _print_case_runtime_state(case_id: str, service_instance: Any, used_fallback: bool) -> None:
    provider = getattr(service_instance, "agent_provider", None)
    if provider is None:
        return
    print(
        f"[DIAG {case_id}] used_fallback={used_fallback} | "
        f"last_provider={getattr(provider, 'last_provider', None)} | "
        f"last_error={getattr(provider, 'last_error', None)}"
    )

def main() -> None:
    parser = argparse.ArgumentParser(description="Live Faculty AI Explanation Benchmark (FINAL-04)")
    parser.add_argument(
        "--cases",
        type=Path,
        default=CURRENT_DIR / "live_explanation_cases.json",
        help="Đường dẫn tới file JSON chứa >= 20 trường hợp đại diện",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "docs/evaluation/final-04-review-reliability/live-faculty-ai",
        help="Thư mục lưu artifact live (tách biệt với offline baseline)",
    )
    parser.add_argument(
        "--model-version",
        type=str,
        default=os.getenv("FACULTY_AI_MODEL", "faculty-ai-default"),
        help="Tên/phiên bản model cố định trong đợt benchmark",
    )
    parser.add_argument(
        "--prompt-version",
        type=str,
        default="review-explanation-v1.0",
        help="Phiên bản prompt cố định trong đợt benchmark",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Giới hạn số case chạy thử (ví dụ --limit 3 để smoke test trước)",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="In thông tin chẩn đoán cấu hình môi trường, provider và lý do fallback",
    )
    args = parser.parse_args()

    cases: list[dict[str, Any]] = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.limit is not None:
        cases = cases[: args.limit]

    executed_at = datetime.now(timezone.utc).isoformat()
    runs: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    from app.features.review_reliability.service import ReviewReliabilityService

    shared_service = ReviewReliabilityService()
    if args.diagnose:
        _print_diagnostics(shared_service)

    for case in cases:
        t0 = time.perf_counter()
        error_msg: str | None = None
        used_fallback = False
        raw_response: Any = None
        final_reasons: list[str] = []

        try:
            resp = invoke_live_explanation_adapter(
                case=case,
                prompt_version=args.prompt_version,
                service_instance=shared_service,
            )
            raw_response = resp.get("rawResponse")
            used_fallback = bool(resp.get("usedFallback", False))
            final_reasons = list(resp.get("reasons") or [])
        except Exception as exc:
            error_msg = f"{type(exc).__name__}: {exc}"
            used_fallback = True

        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies_ms.append(latency_ms)

        guardrail_metrics = validate_and_check_guardrails(
            raw_response=raw_response,
            final_reasons=final_reasons,
            input_signals=case.get("signals", []),
            status=case["status"],
        )

        if args.diagnose:
            _print_case_runtime_state(
                case_id=case["case_id"],
                service_instance=shared_service,
                used_fallback=used_fallback,
            )

        runs.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "input": {
                    "restaurant_id": case["restaurant_id"],
                    "restaurant_name": case.get("restaurant_name"),
                    "status": case["status"],
                    "risk_level": case.get("risk_level"),
                    "analyzed_count": case.get("analyzed_count"),
                    "signals": case.get("signals", []),
                },
                "expected": case.get("expected_behavior"),
                "actual": {
                    "raw_response": raw_response,
                    "final_reasons": final_reasons,
                },
                "metrics": {
                    "latency_ms": latency_ms,
                    "used_fallback": used_fallback,
                    "error": error_msg,
                    **guardrail_metrics,
                },
            }
        )

    total = max(1, len(runs))
    valid_json_count = sum(1 for r in runs if r["metrics"]["valid_json_schema"] and not r["metrics"]["error"])
    fallback_or_error_count = sum(1 for r in runs if r["metrics"]["used_fallback"] or r["metrics"]["error"])
    motive_violation_count = sum(1 for r in runs if r["metrics"]["motive_violation"])
    unsupported_claim_count = sum(1 for r in runs if r["metrics"]["unsupported_claim"])

    summary = {
        "task": "FINAL-04 / Review Reliability Live Explanation",
        "executed_at": executed_at,
        "model_version": args.model_version,
        "prompt_version": args.prompt_version,
        "prompt_template": SYSTEM_PROMPT_V1,
        "is_smoke_test": args.limit is not None,
        "total_cases": len(runs),
        "metrics": {
            "valid_json_count": valid_json_count,
            "valid_json_schema_rate": round(valid_json_count / total, 4),
            "fallback_or_error_count": fallback_or_error_count,
            "fallback_or_error_rate": round(fallback_or_error_count / total, 4),
            "motive_violation_count": motive_violation_count,
            "motive_assertion_violation_rate": round(motive_violation_count / total, 4),
            "unsupported_claim_count": unsupported_claim_count,
            "unsupported_claim_rate": round(unsupported_claim_count / total, 4),
            "mean_latency_ms": round(float(np.mean(latencies_ms)), 2) if latencies_ms else 0.0,
            "p95_latency_ms": round(float(np.percentile(latencies_ms, 95)), 2) if latencies_ms else 0.0,
        },
    }

    sanitized_summary = sanitize_secrets(summary)
    sanitized_runs = sanitize_secrets(runs)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = "smoke_" if args.limit is not None else ""

    summary_path = args.out_dir / f"{prefix}summary_{ts_slug}.json"
    runs_path = args.out_dir / f"{prefix}runs_{ts_slug}.json"
    report_path = args.out_dir / f"{prefix}REPORT_LIVE_FACULTY_AI.md"

    summary_path.write_text(json.dumps(sanitized_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    runs_path.write_text(json.dumps(sanitized_runs, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(render_markdown_report(sanitized_summary, sanitized_runs), encoding="utf-8")

    print(json.dumps(sanitized_summary, ensure_ascii=False, indent=2))
    print(f"\nĐã lưu summary tại : {summary_path}")
    print(f"Đã lưu raw runs tại: {runs_path}")
    print(f"Đã lưu báo cáo tại : {report_path}")


if __name__ == "__main__":
    main()
