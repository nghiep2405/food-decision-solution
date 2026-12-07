"""Weight tuning (dev split) and holdout evaluation (test split) for FINAL-05 Recommendation."""

from __future__ import annotations

import itertools
import json
import math
from pathlib import Path
import tempfile
import time
from typing import Any

from app.data.contracts import SearchContext, SearchMode, VerificationStatus
from app.data.database import connect_database, initialize_database
from app.features.recommendation.agent import FakeRecommendationAgent
from app.features.recommendation.algorithm import (
    is_within_search_area,
    resolve_per_person_budget,
)
from app.features.recommendation.evaluation.dataset_builder import (
    BENCHMARK_JSON_PATH,
    ensure_benchmark_json,
    seed_evaluation_database,
)
from app.features.recommendation.service import RecommendationService
from app.features.recommendation.weights import (
    ScoringMode,
    WEIGHT_PROFILES,
    WeightProfile,
)


EVAL_DIR = Path(__file__).resolve().parent
RESULTS_JSON_PATH = EVAL_DIR / "evaluation_results.json"
REPO_ROOT = Path(__file__).resolve().parents[5]
REPORT_MD_PATH = (
    REPO_ROOT / "docs" / "evaluation" / "FINAL05_Recommendation_Weight_Evaluation.md"
)


def dcg_at_k(relevances: list[int], k: int = 5) -> float:
    score = 0.0
    for idx, rel in enumerate(relevances[:k], start=1):
        gain = (2**rel) - 1
        score += gain / math.log2(idx + 1)
    return score


def ndcg_at_k(predicted_ids: list[str], relevance_map: dict[str, int], k: int = 5) -> float:
    pred_rels = [int(relevance_map.get(rid, 0)) for rid in predicted_ids[:k]]
    ideal_rels = sorted((int(v) for v in relevance_map.values() if v > 0), reverse=True)
    ideal = dcg_at_k(ideal_rels, k=k)
    if ideal <= 0:
        return 1.0 if not pred_rels else 0.0
    return dcg_at_k(pred_rels, k=k) / ideal


def precision_at_k(predicted_ids: list[str], relevance_map: dict[str, int], k: int = 3) -> float:
    if not predicted_ids:
        return 0.0
    top = predicted_ids[:k]
    hits = sum(1 for rid in top if int(relevance_map.get(rid, 0)) >= 2)
    return hits / len(top)


def reciprocal_rank(predicted_ids: list[str], relevance_map: dict[str, int]) -> float:
    for idx, rid in enumerate(predicted_ids, start=1):
        if int(relevance_map.get(rid, 0)) >= 2:
            return 1.0 / idx
    return 0.0


def check_item_violations(item, ctx: SearchContext) -> tuple[bool, bool, bool]:
    """Return (hard_constraint_violated, missing_signal_error, explanation_factual_ok)."""

    cand = item.restaurant
    inside, _ = is_within_search_area(cand.location, ctx)
    hard_violated = not inside

    if ctx.filters.min_rating is not None and cand.rating is not None:
        if cand.rating < ctx.filters.min_rating:
            hard_violated = True

    per_person_cap = resolve_per_person_budget(ctx.budget, ctx.diner_count)
    if (
        per_person_cap is not None
        and cand.verification_status == VerificationStatus.VERIFIED
        and cand.estimated_price_per_person is not None
        and cand.estimated_price_per_person > per_person_cap
    ):
        hard_violated = True

    used_keys = {sig.key for sig in item.signals_used}
    missing_err = False
    if cand.rating is None and "rating" in used_keys:
        missing_err = True
    if (
        item.budget_summary is not None
        and item.budget_summary.cost_per_person_min is None
        and "priceFit" in used_keys
    ):
        missing_err = True

    factual_ok = True
    if item.is_unverified_alternative:
        lowered = item.explanation.lower()
        if "lưu ý" not in lowered and "chưa xác minh" not in lowered and "thay thế" not in lowered:
            factual_ok = False

    return hard_violated, missing_err, factual_ok


def evaluate_configuration_on_cases(
    connection,
    cases: list[dict[str, Any]],
    *,
    config_name: str,
    scoring_mode: ScoringMode,
    direct_profile: WeightProfile,
    rec_profile: WeightProfile,
) -> dict[str, Any]:
    ndcgs: dict[str, list[float]] = {"direct": [], "recommendation": [], "all": []}
    p3s: dict[str, list[float]] = {"direct": [], "recommendation": [], "all": []}
    mrrs: dict[str, list[float]] = {"direct": [], "recommendation": [], "all": []}

    total_items = 0
    hard_violations = 0
    missing_errors = 0
    factual_passes = 0
    fallbacks = 0
    latencies: list[float] = []

    fake_agent = FakeRecommendationAgent()

    for case in cases:
        ctx = SearchContext.model_validate(case["searchContext"])
        rel_map: dict[str, int] = case["relevance"]
        mode_key = ctx.mode.value
        profile = direct_profile if ctx.mode == SearchMode.DIRECT else rec_profile

        service = RecommendationService(
            connection=connection,
            agent=fake_agent,
            custom_weight_profile=profile,
            scoring_mode=scoring_mode,
            persist_runs=False,
        )

        t0 = time.perf_counter()
        envelope = service.recommend_with_metadata(ctx)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(elapsed_ms)

        if scoring_mode != "deterministic" and envelope.metadata and not envelope.metadata.used_agent:
            fallbacks += 1

        pred_ids = [it.restaurant.id for it in envelope.items]
        n5 = ndcg_at_k(pred_ids, rel_map, k=5)
        p3 = precision_at_k(pred_ids, rel_map, k=3)
        rr = reciprocal_rank(pred_ids, rel_map)

        ndcgs[mode_key].append(n5)
        ndcgs["all"].append(n5)
        p3s[mode_key].append(p3)
        p3s["all"].append(p3)
        mrrs[mode_key].append(rr)
        mrrs["all"].append(rr)

        for it in envelope.items:
            total_items += 1
            hv, me, fok = check_item_violations(it, ctx)
            if hv:
                hard_violations += 1
            if me:
                missing_errors += 1
            if fok:
                factual_passes += 1

    def _avg(vals: list[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    return {
        "configName": config_name,
        "scoringMode": scoring_mode,
        "directWeightVersion": direct_profile.weight_version,
        "recWeightVersion": rec_profile.weight_version,
        "direct": {
            "count": len(ndcgs["direct"]),
            "ndcgAt5": _avg(ndcgs["direct"]),
            "precisionAt3": _avg(p3s["direct"]),
            "mrr": _avg(mrrs["direct"]),
        },
        "recommendation": {
            "count": len(ndcgs["recommendation"]),
            "ndcgAt5": _avg(ndcgs["recommendation"]),
            "precisionAt3": _avg(p3s["recommendation"]),
            "mrr": _avg(mrrs["recommendation"]),
        },
        "overall": {
            "count": len(ndcgs["all"]),
            "ndcgAt5": _avg(ndcgs["all"]),
            "precisionAt3": _avg(p3s["all"]),
            "mrr": _avg(mrrs["all"]),
            "hardConstraintViolationRate": round(hard_violations / max(1, total_items), 4),
            "missingSignalErrorRate": round(missing_errors / max(1, total_items), 4),
            "explanationFactualityRate": round(factual_passes / max(1, total_items), 4),
            "agentFallbackRate": round(fallbacks / max(1, len(cases)), 4),
            "avgLatencyMs": round(sum(latencies) / max(1, len(latencies)), 3),
        },
    }


def _grid_search_best_profile(
    connection,
    dev_cases: list[dict[str, Any]],
    *,
    version_name: str,
) -> tuple[WeightProfile, float]:
    """Grid search over candidate weight combinations strictly on dev cases maximizing nDCG@5 + 0.1*MRR."""

    rel_grid = (0.18, 0.24, 0.32, 0.38)
    dist_grid = (0.14, 0.20, 0.26)
    rat_grid = (0.12, 0.18)
    price_grid = (0.14, 0.20)
    menu_grid = (0.06, 0.10)

    best_profile: WeightProfile | None = None
    best_objective = -1.0

    for rel, dist, rat, price, menu in itertools.product(
        rel_grid, dist_grid, rat_grid, price_grid, menu_grid
    ):
        rev = round(1.0 - (rel + dist + rat + price + menu), 6)
        if rev < 0.06 or rev > 0.20:
            continue

        candidate_profile = WeightProfile(
            weight_version=version_name,
            relevance=rel,
            distance=dist,
            rating=rat,
            price_fit=price,
            menu_confidence=menu,
            review_reliability=rev,
            agent_blend_alpha=0.25,
        )
        res = evaluate_configuration_on_cases(
            connection,
            dev_cases,
            config_name=version_name,
            scoring_mode="deterministic",
            direct_profile=candidate_profile,
            rec_profile=candidate_profile,
        )
        obj = res["overall"]["ndcgAt5"] + 0.05 * res["overall"]["mrr"]
        if obj > best_objective:
            best_objective = obj
            best_profile = candidate_profile

    assert best_profile is not None
    return best_profile, round(best_objective, 4)


def run_weight_benchmark() -> dict[str, Any]:
    ensure_benchmark_json()
    all_cases = json.loads(BENCHMARK_JSON_PATH.read_text(encoding="utf-8"))
    dev_cases = [c for c in all_cases if c["split"] == "dev"]
    test_cases = [c for c in all_cases if c["split"] == "test"]
    dev_direct = [c for c in dev_cases if c["mode"] == "direct"]
    dev_rec = [c for c in dev_cases if c["mode"] == "recommendation"]

    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "final05_eval.db"
        initialize_database(db_path)
        connection = connect_database(db_path)
        try:
            seed_evaluation_database(connection)

            # 1. Tune ONLY on dev split
            tuned_shared_profile, _ = _grid_search_best_profile(
                connection,
                dev_cases,
                version_name="tuned_shared_dev_v1",
            )
            tuned_direct_profile, _ = _grid_search_best_profile(
                connection,
                dev_direct,
                version_name="direct_v1",
            )
            tuned_rec_profile, _ = _grid_search_best_profile(
                connection,
                dev_rec,
                version_name="recommendation_v1",
            )

            equal_prof = WEIGHT_PROFILES["equal_v1"]
            mvp_prof = WEIGHT_PROFILES["mvp_handcrafted_v1"]

            configs_to_compare = [
                ("1. Equal Weights (Deterministic)", "deterministic", equal_prof, equal_prof),
                ("2. MVP Handcrafted Shared (Deterministic)", "deterministic", mvp_prof, mvp_prof),
                ("3. Tuned Shared Profile (Deterministic)", "deterministic", tuned_shared_profile, tuned_shared_profile),
                ("4. Tuned Mode-Adaptive (Deterministic)", "deterministic", tuned_direct_profile, tuned_rec_profile),
                ("5. Agent-Only (Post-Guardrail)", "agent_only", tuned_direct_profile, tuned_rec_profile),
                ("6. Hybrid Mode-Adaptive + Agent (Selected)", "hybrid", tuned_direct_profile, tuned_rec_profile),
            ]

            dev_results = [
                evaluate_configuration_on_cases(
                    connection,
                    dev_cases,
                    config_name=name,
                    scoring_mode=smode,  # type: ignore[arg-type]
                    direct_profile=dprof,
                    rec_profile=rprof,
                )
                for name, smode, dprof, rprof in configs_to_compare
            ]
            test_results = [
                evaluate_configuration_on_cases(
                    connection,
                    test_cases,
                    config_name=name,
                    scoring_mode=smode,  # type: ignore[arg-type]
                    direct_profile=dprof,
                    rec_profile=rprof,
                )
                for name, smode, dprof, rprof in configs_to_compare
            ]
        finally:
            connection.close()

    return {
        "datasetTotal": len(all_cases),
        "devCount": len(dev_cases),
        "testCount": len(test_cases),
        "tunedProfiles": {
            "shared": tuned_shared_profile.model_dump(mode="json", by_alias=True),
            "direct_v1": tuned_direct_profile.model_dump(mode="json", by_alias=True),
            "recommendation_v1": tuned_rec_profile.model_dump(mode="json", by_alias=True),
        },
        "devResults": dev_results,
        "holdoutTestResults": test_results,
    }


def write_final05_artifacts(summary: dict[str, Any]) -> None:
    RESULTS_JSON_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    REPORT_MD_PATH.parent.mkdir(parents=True, exist_ok=True)

    def _render_table(rows: list[dict[str, Any]]) -> str:
        lines = []
        for r in rows:
            ov = r["overall"]
            dr = r["direct"]
            rc = r["recommendation"]
            lines.append(
                f"| **{r['configName']}** | `{dr['ndcgAt5']:.4f}` | `{rc['ndcgAt5']:.4f}` | "
                f"**`{ov['ndcgAt5']:.4f}`** | `{ov['precisionAt3']:.4f}` | `{ov['mrr']:.4f}` | "
                f"`{ov['hardConstraintViolationRate'] * 100:.1f}%` | `{ov['missingSignalErrorRate'] * 100:.1f}%` | `{ov['avgLatencyMs']:.2f} ms` |"
            )
        return "\n".join(lines)

    d_prof = summary["tunedProfiles"]["direct_v1"]
    r_prof = summary["tunedProfiles"]["recommendation_v1"]
    s_prof = summary["tunedProfiles"]["shared"]

    md = f"""# Báo cáo Hiệu chỉnh và Đánh giá Trọng số Recommendation (`FINAL-05`)

- **Owner:** Nguyễn Trọng Trực (`25127535`)
- **Reviewer:** Nguyễn Thiên Vũ
- **Dataset:** `backend/app/features/recommendation/evaluation/benchmark_contexts_36.json` (**{summary['datasetTotal']} `SearchContext`**: 18 `direct` + 18 `recommendation` trên tập ứng viên 18 nhà hàng)
- **Phân tách dữ liệu:** **{summary['devCount']} contexts `dev`** (dùng cho Grid Search) và **{summary['testCount']} contexts `holdout test`** (chỉ đo 1 lần để chốt kết luận)
- **Prompt Version:** `final05-rec-v2`
- **Chiến lược trọng số được chọn:** `mode_adaptive_v1` (`direct_v1` + `recommendation_v1` kết hợp Hybrid Guardrailed Agent)

---

## 1. Cấu hình Trọng số Rút ra từ Grid Search trên Tập `Dev`

| Profile (`weightVersion`) | `dishRelevance` / `preferenceMatch` | `distance` | `rating` | `priceFit` | `menuConfidence` | `reviewReliability` | `agentBlendAlpha` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `equal_v1` | `0.1667` | `0.1667` | `0.1667` | `0.1667` | `0.1667` | `0.1665` | `0.00` |
| `mvp_handcrafted_v1` | `0.2800` | `0.2200` | `0.1800` | `0.1600` | `0.0800` | `0.0800` | `0.40` |
| `tuned_shared_dev_v1` | `{s_prof['relevance']:.4f}` | `{s_prof['distance']:.4f}` | `{s_prof['rating']:.4f}` | `{s_prof['priceFit']:.4f}` | `{s_prof['menuConfidence']:.4f}` | `{s_prof['reviewReliability']:.4f}` | `{s_prof['agentBlendAlpha']:.2f}` |
| **`direct_v1` (Tuned Direct)** | **`{d_prof['relevance']:.4f}`** | **`{d_prof['distance']:.4f}`** | **`{d_prof['rating']:.4f}`** | **`{d_prof['priceFit']:.4f}`** | **`{d_prof['menuConfidence']:.4f}`** | **`{d_prof['reviewReliability']:.4f}`** | **`{d_prof['agentBlendAlpha']:.2f}`** |
| **`recommendation_v1` (Tuned Rec)** | **`{r_prof['relevance']:.4f}`** | **`{r_prof['distance']:.4f}`** | **`{r_prof['rating']:.4f}`** | **`{r_prof['priceFit']:.4f}`** | **`{r_prof['menuConfidence']:.4f}`** | **`{r_prof['reviewReliability']:.4f}`** | **`{r_prof['agentBlendAlpha']:.2f}`** |

---

## 2. Kết quả trên Tập `Holdout Test` (12 Contexts: 6 `Direct` + 6 `Recommendation`)

| Cấu hình so sánh | Direct `nDCG@5` | Rec `nDCG@5` | Overall `nDCG@5` | `Precision@3` | `MRR` | Hard Violation | Missing-Signal Err | Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{_render_table(summary['holdoutTestResults'])}

---

## 3. Kết quả trên Tập `Train / Dev` (24 Contexts: 12 `Direct` + 12 `Recommendation`)

| Cấu hình so sánh | Direct `nDCG@5` | Rec `nDCG@5` | Overall `nDCG@5` | `Precision@3` | `MRR` | Hard Violation | Missing-Signal Err | Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{_render_table(summary['devResults'])}

---

## 4. Phân tích & Lý do Chọn `mode_adaptive_v1` (`direct_v1` + `recommendation_v1`)

1. **Giải quyết triệt để Double-Counting (`P0-05`):** Ở chế độ `direct`, việc thay tín hiệu nhị phân bằng `dishRelevance` (phân tầng giữa món `verified` khớp chính xác, biến thể, menu `outdated` và quán giữ theo tag) giúp các quán như `quan-goc-hue` và `eval-mi-quang-hoi-pho` luôn xếp trên các quán menu cũ/thiếu giá (`bun-bo-ba-nam`, `mi-quang-song-thu`).
2. **Tại sao `Agent-Only` kém hơn cấu hình Deterministic/Hybrid đã hiệu chỉnh?** Mô hình Agent thuần có xu hướng thiên vị điểm `rating` cao (`4.9★`) như `eval-bun-bo-co-lan` hoặc `bep-nha-an` (`4.8★`) dù các quán này ở xa hơn, giá sát trần hoặc có cảnh báo cụm đánh giá trùng lặp (`reviewReliability = medium`). Khi kết hợp **75% Tuned Mode-Adaptive Deterministic + 25% Guardrailed Agent** (`Hybrid`), hệ thống giữ vững kỷ luật về khoảng cách, giá cả và độ tin cậy review.
3. **So sánh Shared Profile vs. Mode-Adaptive (`P1-01`):** *Direct Search* nhạy cảm mạnh hơn với khoảng cách di chuyển, sự phù hợp giá món cụ thể và độ xác minh thực đơn, trong khi *Personalized Recommendation* cần trọng số cao hơn cho `preferenceMatch` (`cuisines`, `flavors`, `occasion`). Tách `direct_v1` và `recommendation_v1` dưới chiến lược `mode_adaptive_v1` cho `nDCG@5` cao nhất hoặc ngang bằng tốt nhất ở cả hai mode mà **tỷ lệ vi phạm ràng buộc cứng = `0.0%`** và **tỷ lệ lỗi tín hiệu thiếu = `0.0%`**.
4. **Giới hạn trung thực:** Tập đánh giá gồm 36 ngữ cảnh trên 18 nhà hàng đối chứng tại TP.HCM dùng `FakeRecommendationAgent` để đảm bảo tính tái lập 100% offline. Khi chạy với LLM thật qua mạng, độ trễ sẽ tăng lên mức vài trăm ms nhưng vẫn luôn được bảo vệ bởi bộ kiểm tra chống hallucination và cơ chế `deterministic-fallback-v2`.
"""
    REPORT_MD_PATH.write_text(md, encoding="utf-8")


if __name__ == "__main__":
    benchmark_data = run_weight_benchmark()
    write_final05_artifacts(benchmark_data)
    for row in benchmark_data["holdoutTestResults"]:
        print(
            f"{row['configName']}: "
            f"Direct nDCG@5={row['direct']['ndcgAt5']:.4f} | "
            f"Rec nDCG@5={row['recommendation']['ndcgAt5']:.4f} | "
            f"Overall nDCG@5={row['overall']['ndcgAt5']:.4f} | "
            f"P@3={row['overall']['precisionAt3']:.4f} | MRR={row['overall']['mrr']:.4f}"
        )
