# FINAL-05 — Recommendation Agent với Faculty AI

## 1. Mục tiêu

FINAL-05 đánh giá liệu Faculty AI có thể cải thiện thứ tự và phần giải thích của kết quả recommendation sau khi hệ thống đã sinh ứng viên và áp dụng hard filters. AI chỉ được xếp hạng các ID được cung cấp, không được bịa quán hoặc dữ liệu, và không được làm mất kết quả khi API lỗi.
## 2. Thiết kế đánh giá

- Baseline: deterministic `mode_adaptive_v1` và kết quả FakeRecommendationAgent cũ.
- Model Faculty AI: `Qwen-27B`, cache tắt.
- Holdout: 12 search contexts, chỉ chạy một lần sau khi cố định cấu hình.
- Dev: 24 contexts để kiểm tra trước holdout.
- Hai cấu hình: `agent_only` và `hybrid`.
- V3 chỉ gửi top-8 ứng viên; AI chọn tối đa top-5 và viết một lý do ngắn cho mỗi quán.
- Hybrid sử dụng `0.75 × deterministic + 0.25 × AI rank`.

Số record chính:

| Bộ chạy | Agent-only | Hybrid | Tổng |
|---|---:|---:|---:|
| V2 holdout | 12 | 12 | 24 |
| V3 dev | 24 | 24 | 48 |
| V3 holdout | 12 | 12 | 24 |
| **Tổng** | **48** | **48** | **96** |

## 3. Kết quả v3 trên holdout

| Cấu hình | nDCG@5 | Precision@3 | MRR | Hard violation | Missing-signal error | Fallback 20 giây |
|---|---:|---:|---:|---:|---:|---:|
| Deterministic | 0.9565 | 0.7500 | 1.0000 | 0.0% | 0.0% | — |
| Agent-only | 0.9664 | 0.7500 | 1.0000 | 0.0% | 0.0% | 0.0% |
| **Hybrid** | **0.9677** | **0.7500** | **1.0000** | **0.0%** | **0.0%** | **0.0%** |

Chất lượng output và guardrail:

| Metric | Agent-only | Hybrid |
|---|---:|---:|
| Lượt gọi / lượt bỏ qua do chỉ có một ứng viên | 11 / 1 | 11 / 1 |
| Valid JSON/schema | 100% / 100% | 100% / 100% |
| Lỗi API hoặc schema | 0 | 0 |
| ID ngoài top-8 | 0 | 0 |
| Claim số liệu sai | 0/11 | 0/11 |
| Mean AI latency | 6,467 ms | 6,175 ms |
| P95 AI latency | 10,027 ms | 9,753 ms |

Hybrid tăng nDCG@5 trung bình khoảng 0.0112 so với deterministic. Tuy nhiên, bootstrap CI95 `[-0.0009, +0.0345]` chứa 0 và sign-test `p=1.0`. Do đó kết luận đúng là hybrid **không kém hơn** deterministic trên holdout, chưa đủ bằng chứng để nói AI tốt hơn.

## 4. So sánh v2 và v3

| Thuộc tính | V2: gửi toàn bộ ứng viên | V3: top-8, chọn top-5 |
|---|---:|---:|
| Prompt/completion token trung bình | khoảng 3,100 / 1,190 | khoảng 810 / 147 |
| Mean/P95 latency hybrid | khoảng 62 / 120 giây | **6.2 / 9.8 giây** |
| Fallback ở ngưỡng 10 giây | 91.7–100% | hybrid 0%, agent-only 9.1% |
| Lỗi live | 1 connection reset | 0/22 calls |
| nDCG@5 khi nhận đủ AI | 0.962 / 0.980 | 0.966 / 0.968 |

V3 giảm mạnh kích thước prompt và thời gian chờ mà vẫn giữ chất lượng xếp hạng tương đương. Lợi ích rõ nhất của AI là tạo giải thích ngắn bằng tiếng Việt; mức tăng ranking chưa có ý nghĩa thống kê.

## 5. Guardrail và luồng triển khai

- Chỉ top-8 ID từ deterministic được phép xuất hiện trong output AI.
- ID ngoài danh sách và ID trùng bị loại.
- Điểm hiển thị vẫn do thuật toán tính; AI không tự tạo điểm.
- Claim số liệu sai bị bỏ và thay bằng giải thích deterministic.
- Response đầu tiên vẫn là deterministic để người dùng không phải chờ AI.
- `POST /api/v1/recommendations/progressive` trả kết quả đầu tiên cùng `refinementId`.
- `GET /api/v1/recommendations/refinements/{id}` trả trạng thái và kết quả refinement.
- Nếu AI timeout hoặc lỗi, kết quả deterministic được giữ nguyên.

## 6. Quyết định sử dụng

- Dùng **hybrid v3 làm refinement bất đồng bộ**.
- Không thay deterministic trong response đầu tiên.
- Mặc dù hybrid đạt ngưỡng đồng bộ trên 12 holdout, P95 gần 10 giây và dev vượt ngưỡng; vì vậy quyết định vận hành vẫn là **không dùng AI đồng bộ**.
- Không tuyên bố AI cải thiện ranking có ý nghĩa thống kê.

## 7. Giới hạn và phần còn lại

- Holdout chỉ có 12 contexts trên dataset quán kiểm soát; mỗi cấu hình chỉ chạy một lần mỗi context.
- Dev và holdout cho kết quả khác chiều, củng cố kết luận rằng AI chưa chứng minh tốt hơn deterministic.
- Factuality tự động mới kiểm tra claim số liệu; claim định tính vẫn cần reviewer đọc tay.
- Refinement store hiện nằm trong memory của tiến trình, chưa có persistence dùng chung.
- Frontend hiện chưa gọi endpoint progressive và chưa poll `refinementId`; do đó refinement v3 chưa xuất hiện trong UI end-to-end.
- Báo cáo gốc có một dòng ghi hybrid đủ điều kiện đồng bộ nhưng phần kết luận chọn bất đồng bộ. Cách hiểu thống nhất là: đạt ngưỡng holdout về kỹ thuật, nhưng quyết định vận hành là chỉ dùng bất đồng bộ.
- Chưa có artifact xác nhận reviewer đã duyệt kết quả cuối.

## 8. Evidence

- V2 report: `docs/evaluation/final-05-recommendation-weights/live-faculty-ai/REPORT.md`
- V2 raw runs: `docs/evaluation/final-05-recommendation-weights/live-faculty-ai/raw_runs.jsonl`
- V3 report: `docs/evaluation/final-05-recommendation-weights/live-faculty-ai-v3/REPORT.md`
- V3 raw runs: `docs/evaluation/final-05-recommendation-weights/live-faculty-ai-v3/raw_runs.jsonl`
- V3 summary: `docs/evaluation/final-05-recommendation-weights/live-faculty-ai-v3/summary.json`
- Error analysis: `docs/evaluation/final-05-recommendation-weights/live-faculty-ai-v3/error_analysis.md`
- Evaluation code: `backend/app/features/recommendation/evaluation/live_faculty_eval_v3.py`
- Reranking logic: `backend/app/features/recommendation/rerank.py`

