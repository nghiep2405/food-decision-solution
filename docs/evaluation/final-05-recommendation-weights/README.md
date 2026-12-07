# FINAL-05 — Hiệu chỉnh và đánh giá trọng số recommendation

- **Owner:** Nguyễn Trọng Trực (`25127535`)
- **Reviewer:** Nguyễn Thiên Vũ
- **Feature commit:** `a716c2f` — mode-adaptive weight tuning và 36-context evaluation.
- **Integrated equivalent:** `7cc69bb` trên lịch sử local `main`.
- **Result provenance:** raw JSON trong thư mục này có Git blob hash `3b4edbe7...`, khớp chính xác artifact trên branch owner và bản đã tích hợp.
- **Dataset:** 36 SearchContext trên 18 quán; 18 Direct và 18 Recommendation.
- **Split:** 24 dev contexts dùng tuning, 12 holdout contexts chỉ dùng đánh giá cuối.
- **Selected strategy:** `mode_adaptive_v1`, gồm `direct_v1` và `recommendation_v1`, kết hợp hybrid guardrailed agent.

## 1. Trọng số được chọn

| Profile | Relevance | Distance | Rating | Price fit | Menu confidence | Review reliability | Agent alpha |
|---|---:|---:|---:|---:|---:|---:|---:|
| `direct_v1` | 0.24 | 0.14 | 0.12 | 0.20 | 0.10 | 0.20 | 0.25 |
| `recommendation_v1` | 0.38 | 0.14 | 0.12 | 0.14 | 0.10 | 0.12 | 0.25 |

Direct Search tăng vai trò của giá và review reliability sau khi món bắt buộc đã qua hard filter. Recommendation tăng relevance/preference match để phản ánh cuisine, flavor và occasion.

## 2. Holdout test — 12 contexts

| Cấu hình | Direct nDCG@5 | Recommendation nDCG@5 | Overall nDCG@5 | P@3 | MRR | Hard violation | Missing-signal error |
|---|---:|---:|---:|---:|---:|---:|---:|
| Equal deterministic | 0.9911 | 0.9216 | 0.9564 | 0.7222 | 1.0000 | 0.0% | 0.0% |
| MVP handcrafted deterministic | 0.9844 | 0.9177 | 0.9511 | 0.7222 | 1.0000 | 0.0% | 0.0% |
| Tuned shared deterministic | 0.9844 | 0.9219 | 0.9531 | 0.7500 | 1.0000 | 0.0% | 0.0% |
| Mode-adaptive deterministic | 0.9911 | 0.9219 | 0.9565 | 0.7500 | 1.0000 | 0.0% | 0.0% |
| Agent-only post-guardrail | 0.9653 | 0.9106 | 0.9380 | 0.7222 | 1.0000 | 0.0% | 0.0% |
| **Hybrid mode-adaptive + agent** | **0.9911** | **0.9219** | **0.9565** | **0.7500** | **1.0000** | **0.0%** | **0.0%** |

Mọi cấu hình đều đạt explanation factuality `1.0000` và agent fallback rate `0.0000` trong benchmark offline. Hybrid bằng mode-adaptive deterministic về ranking metrics trên holdout, nhưng giữ được đường tích hợp agent sau guardrail.

## 3. Dev benchmark — 24 contexts

| Cấu hình | Overall nDCG@5 | P@3 | MRR |
|---|---:|---:|---:|
| Equal deterministic | 0.9444 | 0.7569 | 1.0000 |
| MVP handcrafted deterministic | 0.9533 | 0.7569 | 1.0000 |
| Tuned shared deterministic | 0.9599 | 0.7708 | 1.0000 |
| Mode-adaptive deterministic | 0.9599 | 0.7708 | 1.0000 |
| Agent-only post-guardrail | 0.9263 | 0.7292 | 1.0000 |
| Hybrid mode-adaptive + agent | 0.9546 | 0.7569 | 1.0000 |

## 4. Kết luận và giới hạn

- Chọn `mode_adaptive_v1` vì đạt hoặc ngang mức nDCG@5 tốt nhất trên holdout, tăng P@3 so với equal/MVP và không vi phạm hard constraints.
- Agent-only thấp hơn, cho thấy không nên để agent thay thế hard filters và deterministic signals.
- Benchmark dùng `FakeRecommendationAgent` để tái lập offline. Số latency khoảng 1–2 ms và agent behavior không đại diện Faculty AI thật qua mạng.
- Dataset chỉ có 36 context/18 quán; cần mở rộng trước khi đưa ra kết luận tổng quát.

## 5. Artifact và cách chạy lại

- [Raw evaluation JSON](evaluation_results.json)
- Dataset: `backend/app/features/recommendation/evaluation/benchmark_contexts_36.json`
- Weight profiles: `backend/app/features/recommendation/weights.py`
- Script: `backend/app/features/recommendation/evaluation/evaluate_weights.py`
- Báo cáo gốc của owner: `docs/evaluation/FINAL05_Recommendation_Weight_Evaluation.md`

Chạy từ thư mục `backend`:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m app.features.recommendation.evaluation.evaluate_weights
```

