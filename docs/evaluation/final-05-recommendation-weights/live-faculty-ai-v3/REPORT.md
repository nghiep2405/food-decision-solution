# FINAL-05 — Vòng cải thiện v3: AI chỉ sắp lại top-8 (Faculty AI thật)

- **Model:** `Qwen-27B` (gateway định tuyến tới `openai/Qwen/Qwen3.8-27B`), `temperature=0`, cache gateway tắt
- **Prompt:** `final05-rerank-v3` (SHA-256 `b3ed1dfbd774034a…`), `max_tokens=320`
- **Cố định trước khi chạy:** K=8 ứng viên gửi đi, AI chọn tối đa N=5 quán. Trọng số là profile dev-tuned cũ, `alpha=0.25` cho hybrid. Không tune gì, kể cả trên dev.
- **Thời điểm chạy (UTC):** 2026-12-12T07:21:13.838706+00:00 → 2026-12-12T07:28:34.280326+00:00 · 62 lượt gọi live
- **Kết quả v2 trước đó không bị ghi đè:** `../live-faculty-ai/`

**Quy tắc chọn:** Cố định trước khi chạy. Trên 12 holdout, một cấu hình v3 được BẬT làm refinement bất đồng bộ khi: (1) nDCG@5 ≥ deterministic, (2) P@3 ≥ deterministic, (3) không có vi phạm ràng buộc cứng và không có ID ngoài top-8 trong danh sách cuối, (4) fallback/lỗi ≤ 10 % với ngân sách 20 s, (5) P95 latency AI ≤ 20 s. Được dùng ĐỒNG BỘ (thay deterministic trong response đầu) chỉ khi thêm P95 ≤ 10 s và fallback ≤ 10 % với 10 s. Nếu (1)–(5) đạt nhưng ΔnDCG@5 không có ý nghĩa thống kê (khoảng tin cậy bootstrap 95 % chứa 0), ghi rõ là 'không kém hơn', không nói là 'tốt hơn'.

## 1. Thay đổi đã làm

1. **Chỉ gửi top-8 của `mode_adaptive_v1`** với trường rút gọn: id, tên, km, rating, số review, giá/người, trạng thái menu, mở cửa, tối đa 2 món khớp, tối đa 4 tag, mức rủi ro review. Prompt v2 trước đây gửi đủ 14 ứng viên với toàn bộ thông tin.
2. **AI chỉ trả thứ tự top-5 và một lý do ngắn cho mỗi quán.** Điểm hiển thị vẫn do thuật toán tính:
   - `agent_only`: dùng thứ tự của AI cho top-5.
   - `hybrid`: xếp theo `0.75·điểm thuật toán + 0.25·điểm theo hạng của AI`.
   - ID ngoài top-8 bị loại. Lý do có số liệu sai bị bỏ và thay bằng giải thích của thuật toán.
3. **Trả deterministic trước, AI cập nhật bất đồng bộ.** `POST /api/v1/recommendations/progressive` trả kết quả thuật toán ngay kèm `refinementId`; client gọi `GET /api/v1/recommendations/refinements/{id}` để lấy bản đã sắp lại (timeout 20 s, lỗi thì giữ nguyên kết quả thuật toán). Endpoint cũ không đổi.

## 2. Holdout (12 context, chạy một lần)

| Cấu hình | Direct nDCG@5 | Rec nDCG@5 | Overall nDCG@5 | P@3 | MRR | Hard viol. | Fallback |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Deterministic `mode_adaptive_v1` | `0.9911` | `0.9219` | **`0.9565`** | `0.7500` | `1.0000` | 0.0% | — |
| v3 `agent_only` (chờ đủ) | `0.9911` | `0.9416` | **`0.9664`** | `0.7500` | `1.0000` | 0.0% | 0.0% |
| v3 `agent_only` (bất đồng bộ, 20 s) | `0.9911` | `0.9416` | **`0.9664`** | `0.7500` | `1.0000` | 0.0% | 0.0% |
| v3 `agent_only` (đồng bộ, 10 s) | `0.9911` | `0.9186` | **`0.9549`** | `0.7500` | `1.0000` | 0.0% | 9.1% |
| v3 `hybrid` (chờ đủ) | `0.9911` | `0.9443` | **`0.9677`** | `0.7500` | `1.0000` | 0.0% | 0.0% |
| v3 `hybrid` (bất đồng bộ, 20 s) | `0.9911` | `0.9443` | **`0.9677`** | `0.7500` | `1.0000` | 0.0% | 0.0% |
| v3 `hybrid` (đồng bộ, 10 s) | `0.9911` | `0.9443` | **`0.9677`** | `0.7500` | `1.0000` | 0.0% | 0.0% |

| Chỉ số | `agent_only` | `hybrid` |
| :--- | :---: | :---: |
| Lượt gọi / bỏ qua (1 ứng viên) | 11 / 1 | 11 / 1 |
| Valid-JSON / schema-valid | 100.0% / 100.0% | 100.0% / 100.0% |
| Lỗi | 0 | 0 |
| Lượt có ID ngoài top-8 (bị loại) | 0  | 0  |
| Claim số liệu kiểm / sai | 11 / 0 | 11 / 0 |
| Giải thích AI được dùng / bị loại | 33 / 0 | 33 / 0 |
| Latency AI mean / P95 / max | 6,467 ms / 10,027 ms / 10,027 ms | 6,175 ms / 9,753 ms / 9,753 ms |
| Token prompt / completion TB | 810.8 / 146.6 | 810.8 / 146.6 |
| Vượt 10 s / vượt 20 s | 1 / 0 | 0 / 0 |
| Trúng cache gateway | 0 | 0 |

**Kiểm định cặp so với deterministic (nDCG@5 từng context):**
- v3 `agent_only`: chờ đủ: Δ=+0.0099, thắng/hoà/thua 1/10/1, CI95 [-0.0049, +0.0345], sign-test p=1.000. Bất đồng bộ 20 s: Δ=+0.0099, thắng/hoà/thua 1/10/1, CI95 [-0.0049, +0.0345], sign-test p=1.000.
- v3 `hybrid`: chờ đủ: Δ=+0.0112, thắng/hoà/thua 1/10/1, CI95 [-0.0009, +0.0345], sign-test p=1.000. Bất đồng bộ 20 s: Δ=+0.0112, thắng/hoà/thua 1/10/1, CI95 [-0.0009, +0.0345], sign-test p=1.000.

## 3. Dev (24 context, kiểm tra trước holdout, không dùng để tune)

| Cấu hình | Direct nDCG@5 | Rec nDCG@5 | Overall nDCG@5 | P@3 | MRR | Hard viol. | Fallback |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Deterministic `mode_adaptive_v1` | `0.9842` | `0.9356` | **`0.9599`** | `0.7708` | `1.0000` | 0.0% | — |
| v3 `agent_only` (chờ đủ) | `0.9842` | `0.8863` | **`0.9353`** | `0.7431` | `1.0000` | 0.0% | 0.0% |
| v3 `agent_only` (bất đồng bộ, 20 s) | `0.9842` | `0.8863` | **`0.9353`** | `0.7431` | `1.0000` | 0.0% | 0.0% |
| v3 `agent_only` (đồng bộ, 10 s) | `0.9842` | `0.9335` | **`0.9589`** | `0.7570` | `1.0000` | 0.0% | 25.0% |
| v3 `hybrid` (chờ đủ) | `0.9842` | `0.9066` | **`0.9454`** | `0.7570` | `1.0000` | 0.0% | 0.0% |
| v3 `hybrid` (bất đồng bộ, 20 s) | `0.9842` | `0.9066` | **`0.9454`** | `0.7570` | `1.0000` | 0.0% | 0.0% |
| v3 `hybrid` (đồng bộ, 10 s) | `0.9842` | `0.9136` | **`0.9489`** | `0.7570` | `1.0000` | 0.0% | 10.0% |

| Chỉ số | `agent_only` | `hybrid` |
| :--- | :---: | :---: |
| Lượt gọi / bỏ qua (1 ứng viên) | 20 / 4 | 20 / 4 |
| Valid-JSON / schema-valid | 100.0% / 100.0% | 100.0% / 100.0% |
| Lỗi | 0 | 0 |
| Lượt có ID ngoài top-8 (bị loại) | 0  | 0  |
| Claim số liệu kiểm / sai | 56 / 0 | 56 / 0 |
| Giải thích AI được dùng / bị loại | 71 / 0 | 71 / 0 |
| Latency AI mean / P95 / max | 7,514 ms / 10,467 ms / 11,146 ms | 7,233 ms / 10,181 ms / 10,847 ms |
| Token prompt / completion TB | 846.2 / 173.9 | 846.2 / 173.9 |
| Vượt 10 s / vượt 20 s | 5 / 0 | 2 / 0 |
| Trúng cache gateway | 0 | 0 |

**Kiểm định cặp:**
- v3 `agent_only`: chờ đủ: Δ=-0.0246, thắng/hoà/thua 1/18/5, CI95 [-0.0583, +0.0023], sign-test p=0.219. Bất đồng bộ 20 s: Δ=-0.0246, thắng/hoà/thua 1/18/5, CI95 [-0.0583, +0.0023], sign-test p=0.219.
- v3 `hybrid`: chờ đủ: Δ=-0.0145, thắng/hoà/thua 1/18/5, CI95 [-0.0374, +0.0051], sign-test p=0.219. Bất đồng bộ 20 s: Δ=-0.0145, thắng/hoà/thua 1/18/5, CI95 [-0.0374, +0.0051], sign-test p=0.219.

## 4. So với vòng v2 và ý nghĩa thống kê của mức tăng cũ

- v2 `agent_only` (toàn bộ ứng viên, lần đo 11/12): chờ đủ nDCG@5 `0.9617`: Δ=+0.0051, thắng/hoà/thua 1/8/3, CI95 [-0.0209, +0.0416], sign-test p=0.625. Latency TB 60,114 ms, 1189.6 completion token, fallback với 10 s 100.0%.
- v2 `hybrid` (toàn bộ ứng viên, lần đo 11/12): chờ đủ nDCG@5 `0.9796`: Δ=+0.0231, thắng/hoà/thua 3/8/1, CI95 [-0.0034, +0.0550], sign-test p=0.625. Latency TB 62,245 ms, 1216.4 completion token, fallback với 10 s 91.7%.

Mức tăng nDCG@5 của v2 hybrid (0,980 so với 0,957) đến từ 3/12 context (thắng/hoà/thua 3/8/1), sign-test p = 0,625 và khoảng tin cậy bootstrap 95% chứa 0. Vì vậy **không có ý nghĩa thống kê**: chỉ được nói là "không kém hơn" deterministic, không được nói là "tốt hơn".

## 5. Latency: offline tách riêng với AI

- Deterministic (người dùng nhận kết quả đầu tiên): mean 3.24 ms, P95 3.90 ms. Endpoint `progressive` trả về sau đúng khoảng thời gian này.
- AI refinement: xem dòng "Latency AI" ở bảng trên. Thời gian này không chặn kết quả đầu tiên.

## 6. Quyết định

- `agent_only`: bật bất đồng bộ **CÓ**, dùng đồng bộ **KHÔNG**, có ý nghĩa thống kê: **không**
- `hybrid`: bật bất đồng bộ **CÓ**, dùng đồng bộ **CÓ**, có ý nghĩa thống kê: **không**

## 7. Phân tích

**Trước và sau (cùng model, cùng 12 holdout, cùng trọng số cố định):**

| | v2: gửi đủ ứng viên (11/12) | v3: chỉ top-8, AI chọn top-5 (12/12) |
| :--- | :---: | :---: |
| Prompt token / completion token TB | khoảng 3.100 / 1.190 | khoảng 810 / 147 |
| Latency AI mean / P95 | 62 s / 120 s | **6,2 s / 9,8 s** (hybrid) |
| Fallback với ngân sách 10 s | 91,7–100% | 0% (hybrid), 9,1% (agent-only) |
| Lượt lỗi | 1 (connection reset) | 0 / 22 lượt gọi |
| nDCG@5 khi chờ AI trả lời đủ | 0,962 / 0,980 | 0,966 / 0,968 |
| nDCG@5 theo chính sách production | 0,957 (gần như toàn bộ fallback) | **0,968** (hybrid, async 20 s) |
| Người dùng chờ kết quả đầu tiên | 10 s (chờ timeout rồi mới fallback) | **khoảng 3 ms** (deterministic trả ngay) |

**AI thay đổi thứ tự ở đâu:** trên holdout, AI chỉ đổi thứ tự ở 3/11 context:
- `DIR-TEST-03`: đưa `com-tam-pho` lên đầu, nDCG@5 1,0 → 1,0. Hai quán đầu cùng relevance nên không đổi điểm.
- `REC-TEST-06`: kéo `eval-bun-bo-co-lan` từ hạng 4 lên hạng 2, tăng 0,138. Đây là context duy nhất tạo ra mức tăng trung bình.
- `REC-TEST-03`: đổi hạng 2 và 3, giảm 0,004.

Trên dev, AI đổi thứ tự ở 7/20 context. Thường thì AI thay quán thứ 5 bằng một quán rating cao (`quan-goc-hue`, `eval-bun-bo-co-lan`), và 5/24 context bị giảm nDCG@5 (REC-DEV-01/07/08/09/10).

**Ý nghĩa thống kê:** holdout có Δ = +0,011, thắng/hoà/thua 1/10/1, sign-test p = 1,0, CI95 chứa 0. Dev có Δ = −0,015, CI95 cũng chứa 0. Hai split **ngược chiều nhau và đều không có ý nghĩa thống kê**, nên kết luận đúng là: v3 **tương đương** deterministic về xếp hạng, không tốt hơn, cũng không kém hơn một cách chắc chắn. Mức tăng 0,980 của v2 trước đây cũng không có ý nghĩa thống kê (CI95 [−0,003; +0,055], p = 0,625).

**Guardrail:**
- 0 ID ngoài top-8 và 0 ID trùng lặp. Valid-JSON và schema-valid đạt 100% ở cả 64 lượt gọi (dev + holdout + smoke).
- Đã kiểm 67 claim số liệu (giá, rating, km, số review) trong lý do của AI, không có claim nào sai, nên cả 104 lý do của AI đều được dùng.
- Hai cấu hình gửi prompt giống nhau với `temperature = 0`, và AI trả cùng một thứ tự ở 31/31 cặp. Như vậy v3 ổn định hơn hẳn v2 (v2 chỉ 72,7% cặp trùng thứ tự).

**Quyết định:**
- Bật **hybrid v3 làm refinement bất đồng bộ** (`POST /recommendations/progressive`), vì đạt đủ 5 điều kiện của quy tắc chọn trên holdout.
- Response đầu tiên **vẫn là deterministic `mode_adaptive_v1`**. Hybrid cũng đạt điều kiện đồng bộ trên holdout (P95 9,75 s), nhưng sát ngưỡng 10 s, và agent-only cùng prompt có 1/11 lượt vượt 10 s. Trên dev, P95 là 10,2–10,5 s, tức vượt ngưỡng. Vì vậy **không** dùng AI đồng bộ.
- Lợi ích thực tế của AI ở đây là **giải thích ngắn bằng tiếng Việt, đã được kiểm số liệu**, chứ không phải điểm nDCG.

**Giới hạn:** 12 holdout và 24 dev trên 18 quán tổng hợp. Mỗi cấu hình gọi một lần mỗi context, và latency phụ thuộc tải server khoa lúc chạy (12/12, 07:21–07:29 UTC). Phần giải thích chỉ kiểm tự động các claim số liệu; claim định tính (ví dụ "rủi ro thấp", "món khớp") nằm trong `summary.json` để reviewer đọc lại. Store refinement nằm trong bộ nhớ tiến trình, chưa có Redis.

## Phụ lục

- `raw_runs.jsonl`: các lượt gọi live đã xoá secret. `summary.json`: metric và từng lượt (3 view: chờ đủ / 20 s / 10 s), claim, kiểm định thống kê.
- Tính lại không gọi API: `cd backend && python -m app.features.recommendation.evaluation.live_faculty_eval_v3 --report-only`.
