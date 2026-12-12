# FINAL-05 — Recommendation Agent chạy bằng Faculty AI thật (12 holdout contexts)

- **Owner:** Nguyễn Trọng Trực · **Reviewer:** Nguyễn Thiên Vũ
- **Benchmark:** `backend/app/features/recommendation/evaluation/benchmark_contexts_36.json`, chỉ dùng **12 context holdout** (6 direct + 6 recommendation). Không tune gì trên holdout.
- **Trọng số:** đọc cố định từ `evaluation_results.json` offline (`direct_v1`, `recommendation_v1`, tune trên dev; `agentBlendAlpha = 0.25`)
- **Model:** `Qwen-27B` (gateway LiteLLM định tuyến tới `openai/Qwen/Qwen3.8-27B`) · host `api-fit.hcmus.edu.vn` · `temperature=0.1` · `response_format=json_object`
- **Prompt:** `final05-rec-v2` (SHA-256 system prompt `ccac4b3f89493819…`)
- **Thời điểm chạy (UTC):** 2026-12-11T08:04:58.235063+00:00 → 2026-12-11T08:27:01.792400+00:00
- **Số lượt:** 24/24 lượt gọi live (12 cho mỗi cấu hình, gọi riêng). Chưa chạy: không có
- **Cache gateway:** mọi lượt gửi `cache: {"no-cache": true}`. Hai cấu hình dùng prompt giống hệt nhau, nên nếu không tắt cache thì lượt thứ hai chỉ nhận lại kết quả cũ (smoke test cho thấy 0,4 s thay vì 24 s). Số lượt trúng cache: **0**
- **Timeout:** lúc đánh giá chờ tối đa 180.0 s. Dòng *prod* áp lại timeout production 10 s của `FacultyRecommendationAgent`; lượt chậm hơn mức này coi như timeout và dùng `deterministic-fallback-v2`

**Quy tắc chọn (cố định trước khi chạy):** Chọn cấu hình live làm mặc định CHỈ KHI, trên 12 holdout và theo chính sách production (timeout 10 s): (1) nDCG@5 ≥ deterministic mode_adaptive_v1, (2) P@3 ≥ deterministic, (3) hard-constraint violation = 0 và hallucinated ID sau guardrail = 0, (4) fallback/error rate ≤ 10 %, (5) P95 latency AI ≤ 10 s. Nếu không, giữ deterministic mode_adaptive_v1.

## 1. Offline baseline (giữ nguyên, chỉ tính lại để đối chiếu)

Chạy lại deterministic `mode_adaptive_v1` trên holdout cho nDCG@5 = `0.9565`; báo cáo cũ ghi `0.9565`, nên kết quả **khớp**. Agent-only và Hybrid với `FakeRecommendationAgent` trong báo cáo cũ có nDCG@5 lần lượt `0.9380` và `0.9565`.

## 2. So sánh trên 12 holdout

| Cấu hình | Direct nDCG@5 | Rec nDCG@5 | Overall nDCG@5 | P@3 | MRR | Hard violation | Missing-signal err | Fallback · latency TB đầu-cuối |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| Offline: deterministic `mode_adaptive_v1` | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | 0.0% | 0.0% | fallback — · 5.93 ms |
| Offline: FakeAgent agent-only | `0.9653` | `0.9106` | **`0.9380`** | `0.7222` | `1.0000` | 0.0% | 0.0% | fallback 0% · 7.17 ms |
| Offline: FakeAgent hybrid | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | 0.0% | 0.0% | fallback 0% · 7.00 ms |
| **Live agent_only** (chờ AI trả lời) | `0.9844` | `0.9389` | **`0.9617`** | `0.7500` | `0.9583` | 0.0% | 0.0% | fallback 0.0% · 60,120.6 ms |
| **Live agent_only** (prod, timeout 10 s) | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | 0.0% | 0.0% | fallback 100.0% · 10,005.9 ms |
| **Live hybrid** (chờ AI trả lời) | `0.9844` | `0.9747` | **`0.9796`** | `0.7500` | `1.0000` | 0.0% | 0.0% | fallback 8.3% · 57,212.5 ms |
| **Live hybrid** (prod, timeout 10 s) | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | 0.0% | 0.0% | fallback 91.7% · 9,304.3 ms |

*Hard violation* và *missing-signal error* đo trên danh sách cuối sau guardrail, giống báo cáo offline. Ứng viên đã được lọc cứng trước khi gửi cho agent, và guardrail tính lại tín hiệu bằng thuật toán deterministic, nên hai chỉ số này bằng 0 do thiết kế. Mục 3 đo lỗi ở **đầu ra thô** của AI.

## 3. Đầu ra thô của Faculty AI: JSON, ID bịa, tín hiệu và giải thích

| Chỉ số | Live agent-only | Live hybrid |
| :--- | :---: | :---: |
| Valid-JSON rate (mẫu số = mọi lượt, kể cả lỗi mạng) | 100.0% | 91.7% |
| Valid-JSON trên số lượt nhận được phản hồi | 100.0% | 100.0% |
| Schema-valid rate (`AgentRankingResponse`) | 100.0% | 91.7% |
| Tỷ lệ lỗi gọi/JSON/schema | 0.0% | 8.3% |
| Số lượt có `restaurantId` ngoài `allowedCandidateIds` | 0 | 0 |
| Tổng ID bịa (đã bị guardrail loại) | 0 | 0 |
| ID trùng lặp trong một lượt | 0 | 0 |
| Độ phủ `allowedCandidateIds` (agent xếp bao nhiêu % ứng viên) | 100.0% | 91.7% |
| `usedSignals` khai báo tín hiệu không có dữ liệu / tổng khai báo | 6 / 366 | 3 / 367 |
| Explanation factuality (item có lý do từ agent không chứa claim sai) | 98.8% | 100.0% |
| Số claim số liệu (giá, rating, khoảng cách, số review) đã kiểm | 187 | 166 |
| Claim số liệu không khớp dữ liệu | 1 | 0 |
| Fallback/lỗi (prod, timeout 10 s) | 100.0% | 91.7% |

ID bịa: không có.

Ổn định: hai cấu hình gửi prompt giống hệt nhau. Trên 11 cặp, top-1 trùng 100.0%, top-3 trùng trung bình 93.9%, thứ tự trùng hoàn toàn 72.7%.

Lượt lỗi:
- `hybrid:DIR-TEST-05`: `request_error` ReadError: [Errno 104] Connection reset by peer

### Claim trong phần giải thích không khớp dữ liệu (kiểm tự động, reviewer cần xác nhận)

| Cấu hình | Context | Quán | Claim | Câu giải thích |
| :--- | :--- | :--- | :--- | :--- |
| `agent_only` | `REC-TEST-03` | `com-tam-pho` | price = 70000.0 (dữ liệu: [62000.0, 65000.0, 68000.0, 90000.0, 180000.0]) | Menu xác minh rõ ràng, các món đều dưới 70.000đ. |

### 3b. Phân tích từng context (đọc tay output, lần chạy 2026-12-11 08:05–08:27 UTC)

**AI thật khác deterministic ở đâu (view "chờ AI trả lời"):**

| Context | Deterministic nDCG@5 | Agent-only | Hybrid | Nhận xét |
| :--- | :---: | :---: | :---: | :--- |
| `DIR-TEST-03` | 1.0000 | 0.9595 | 0.9595 | AI đưa `com-tam-pho` (gần hơn, 4.3★, 344 review) lên trên `eval-com-tam-dem-sg` (relevance cao nhất). Với alpha 0.25, hybrid vẫn đổi thứ tự. |
| `REC-TEST-03` | 0.7595 | **0.9392** | **0.8977** | Cold-start: AI ưu tiên quán có nhiều review và menu xác minh, khớp nhãn tốt hơn. Đây là nguồn tăng chính. |
| `REC-TEST-05` | 0.9468 | 0.9360 | **1.0000** | Hybrid giữ `bep-nha-an` ở vị trí 2 nhờ phần deterministic, còn agent-only đẩy quán này xuống. |
| `REC-TEST-06` | 0.8251 | **0.7584** | **0.9508** | Agent-only xếp `eval-bun-bo-co-lan` (4.9★) **lên top-1** (MRR 0.5). Đây đúng là thiên lệch rating mà báo cáo offline đã dự đoán. Hybrid kéo `quan-goc-hue` về top-1. |
| 8 context còn lại | — | bằng hoặc ±0 | bằng hoặc ±0 | Thứ tự top-3 giống deterministic. |

Như vậy, mức tăng nDCG@5 của hybrid (+0.023) đến từ **3 context recommendation** (REC-03, REC-05, REC-06). Với 12 context và mỗi context chỉ 1 lượt, đây là **tín hiệu tích cực nhưng chưa đủ để kết luận có ý nghĩa thống kê**. P@3 không đổi (0.75).

**Guardrail với model thật:**

- **Không có `restaurantId` ngoài `allowedCandidateIds`** trong cả 23 phản hồi nhận được, không có ID trùng lặp. Agent xếp đủ 100% ứng viên ở mọi phản hồi hợp lệ.
- **Khai báo tín hiệu sai: 9 lần trên 733 lần khai báo `usedSignals`.** Gồm `priceFit` cho 2 quán ở `DIR-TEST-04` (ngân sách không áp dụng được) và `reviewReliability` cho quán `insufficient_evidence` ở `REC-TEST-02/03`. Guardrail đã loại toàn bộ và ghi warning. Danh sách cuối dùng tín hiệu deterministic nên không bị ảnh hưởng.
- **Claim số liệu:** đã kiểm 353 claim (giá, rating, khoảng cách, số review), tất cả khớp dữ liệu ứng viên, trừ 1 claim bị đánh dấu: `com-tam-pho` ở `REC-TEST-03`: *"các món đều dưới 70.000đ"*. Đọc tay thì prompt chỉ đưa các món 62–68k, nên câu này đúng với dữ liệu agent được thấy, nhưng **khái quát quá mức** thành "các món" của cả menu. Đây là lỗi nhẹ, reviewer xác nhận lại.
- Giờ mở cửa: có 6 lý do khẳng định "đang mở cửa", và cả 6 đều đúng với `openingStatus = open`. Các quán `unknown` được agent ghi là "chưa xác thực". Không có claim rating nào cho quán có `rating = null`, vì bộ kiểm số liệu không đánh dấu trường hợp nào. Claim định tính về món (ví dụ "nước dùng đậm đà") chưa được kiểm tự động; reviewer đọc trong `summary.json`.

**Lỗi và độ ổn định:**

- `hybrid:DIR-TEST-05`: kết nối bị reset sau 1,8 s (`Connection reset by peer`), không có phản hồi. Lượt này **vẫn nằm trong mẫu số**: production fallback về deterministic. Không gọi lại để giữ đúng quy tắc "không loại lượt lỗi".
- Hai cấu hình gửi prompt giống hệt nhau (`temperature = 0.1`). Top-1 trùng 11/11 cặp, nhưng chỉ 8/11 cặp có thứ tự giống hệt. Như vậy cùng một input, model vẫn có thể đổi thứ tự ở vị trí 3–4.

**Vì sao không đạt quy tắc chọn:** output của agent dài (trung bình khoảng 1.190 completion token vì phải viết lý do cho mọi ứng viên). Mỗi lượt mất trung bình khoảng 60 s, context recommendation 14 ứng viên mất tới 127 s. Với timeout production 10 s, agent-only fallback 12/12 và hybrid 11/12, nên chất lượng cuối **trùng hệt deterministic**. Tăng timeout lên 60–120 s thì không chấp nhận được cho UI.

**Hướng tiếp theo (không làm trong lần đo này):** giới hạn agent chỉ xếp top-5 và mỗi quán 1 lý do ngắn để giảm token, hoặc chạy agent bất đồng bộ (hiện deterministic trước, cập nhật giải thích sau). Mọi thay đổi prompt phải đo lại trên dev, rồi mới chạy holdout một lần.

## 4. Latency: offline tách riêng với AI thật

| Loại | Mean | P95 | Ghi chú |
| :--- | :---: | :---: | :--- |
| Offline deterministic (đo lại) | 5.927 ms | 7.900 ms | Không gọi mạng. Báo cáo cũ ghi khoảng 1,5–2 ms |
| Offline FakeAgent hybrid (đo lại) | 7.004 ms | 12.100 ms | |
| **Faculty AI: một lượt gọi, agent-only** | **60,114.0 ms** | **118,691.8 ms** | max 127,099.1 ms; 3111.9 prompt token / 1189.6 completion token |
| **Faculty AI: một lượt gọi, hybrid** | **62,245.4 ms** | **120,259.2 ms** | max 120,259.2 ms |
| Đầu-cuối agent-only (prod, timeout 10 s) | 10,005.9 ms | 10,006.6 ms | |
| Đầu-cuối hybrid (prod, timeout 10 s) | 9,304.3 ms | 10,008.1 ms | |

Số lượt vượt timeout production: agent-only 12/12, hybrid 10/12.

## 5. Quyết định theo quy tắc chọn

- `agent_only`: **KHÔNG ĐẠT** (trượt: fallbackOrErrorRate<=10%, p95AiLatency<=10s)
- `hybrid`: **KHÔNG ĐẠT** (trượt: fallbackOrErrorRate<=10%, p95AiLatency<=10s)

**Mặc định được chọn:** deterministic mode_adaptive_v1 (live agent không đạt).

## 6. Giới hạn

1. Holdout chỉ có 12 context trên 18 quán tổng hợp. Mỗi cấu hình chỉ gọi 1 lần cho mỗi context, nên khoảng tin cậy rộng: chênh 1 context có thể làm nDCG@5 trung bình đổi khoảng 0,01–0,05.
2. Nhãn relevance do nhóm gán khi xây benchmark. Thuật toán deterministic được tune trên dev cùng phân phối, nên có lợi thế so với một LLM chưa từng thấy bộ trọng số.
3. Explanation factuality kiểm tự động các **claim số liệu** (giá, rating, khoảng cách, số review) và cảnh báo "chưa xác minh". Claim định tính (ví dụ "nước dùng đậm đà") chưa được kiểm tự động: toàn bộ lý do nằm trong `summary.json`, cần reviewer đọc lại.
4. Latency phụ thuộc tải của server `api-fit.hcmus.edu.vn` lúc chạy và đường mạng. Dòng *prod* mô phỏng timeout bằng latency đã đo, không gọi lại API.
5. Guardrail luôn tính lại tín hiệu bằng thuật toán deterministic. Vì vậy "missing-signal error = 0" ở danh sách cuối không chứng minh model hiểu tín hiệu thiếu; mục 3 mới đo khai báo tín hiệu sai của model.

## 7. Kết luận có thể bảo vệ khi vấn đáp

- Baseline deterministic `mode_adaptive_v1` trên holdout: nDCG@5 `0.9565`, P@3 `0.7500`, MRR `1.0000`, latency khoảng 5.93 ms.
- Live `agent_only`: khi chờ AI trả lời đủ, nDCG@5 `0.9617` (chênh +0.0052 so với deterministic), P@3 `0.7500`. Theo timeout production 10 s: fallback 100.0%, nDCG@5 `0.9565`. Valid-JSON 100.0%, ID ngoài `allowedCandidateIds` 0, claim số liệu sai 1/187.
- Live `hybrid`: khi chờ AI trả lời đủ, nDCG@5 `0.9796` (chênh +0.0231 so với deterministic), P@3 `0.7500`. Theo timeout production 10 s: fallback 91.7%, nDCG@5 `0.9565`. Valid-JSON 91.7%, ID ngoài `allowedCandidateIds` 0, claim số liệu sai 0/166.
- Theo quy tắc chọn cố định trước khi chạy, mặc định là **deterministic mode_adaptive_v1 (live agent không đạt)**. Không chọn live agent khi metric hoặc độ ổn định kém hơn baseline.
- Guardrail `allowedCandidateIds` và việc tính lại tín hiệu bằng deterministic hoạt động đúng với model thật. Danh sách cuối không chứa quán ngoài ứng viên và không vi phạm ràng buộc cứng.

## 8. File đi kèm

- `raw_runs.jsonl`: mỗi dòng là 1 lượt gọi live (config, context, `allowedCandidateIds`, HTTP body trả về, usage, latency, lỗi). Đã xoá secret và không lưu header.
- `summary.json`: metric từng cấu hình và từng lượt (cả view `live` và `prod`), kết quả kiểm claim, độ ổn định.
- Tái lập: `cd backend && python -m app.features.recommendation.evaluation.live_faculty_eval --report-only`. Lệnh này replay `raw_runs.jsonl` qua `RecommendationService` và không gọi API.
