# FINAL-01 — Vòng cải thiện v2 (Faculty AI thật)

- **Model:** `Qwen-27B` (gateway định tuyến tới `openai/Qwen/Qwen3.8-27B`), `temperature=0`, cache gateway tắt
- **Prompt:** `final01-parse-v1` (cũ) và `final01-parse-v2` (mới: output chỉ gồm trường có giá trị, `max_tokens=220`, quy ước nhãn rõ ràng, 4 ví dụ few-shot tự viết, không lấy từ bộ đánh giá)
- **Timeout production:** 8 s (không đổi). Ngưỡng gọi AI: rule confidence < 0.80. Ngưỡng này cố định theo các nhánh của bảng quyết định, không tune.
- **Thời điểm chạy (UTC):** 2026-12-12T07:14:00.252368+00:00 → 2026-12-12T07:20:33.898306+00:00 · 96 lượt gọi live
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

| Metric | Rule parser (offline) | v1: luôn gọi AI (lần đo trước) | v2: AI thô + schema | v2: luôn gọi AI + merge/guardrail | v2: chỉ gọi AI khi rule kém tự tin |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Exact-context | 95.8% | 83.3% | 72.9% | 87.5% | 95.8% |
| Mode accuracy | 97.9% | 95.8% | 89.6% | 89.6% | 97.9% |
| — mode nhóm `direct` | 100.0% | 100.0% | 93.8% | 93.8% | 100.0% |
| — mode nhóm `recommendation` | 93.8% | 100.0% | 81.2% | 75.0% | 93.8% |
| — mode nhóm `ambiguous` | 100.0% | 87.5% | 93.8% | 100.0% | 100.0% |
| Field F1 | 98.9% | 97.0% | 95.4% | 98.7% | 98.9% |
| Hallucinated-field | 0.0% | 0.0% | 6.2% | 0.0% | 0.0% |
| Câu mơ hồ được hỏi lại (null + câu hỏi) | 16 | 14 | 15 | 16 | 16 |
| Tỷ lệ request có gọi AI | 0% | 100.0% | 0% | 100.0% | 35.4% |
| Fallback (trên tổng request) | — | 43.8% | — | 0.0% | 0.0% |
| Latency đầu-cuối mean | < 2 ms | 7,540 ms | < 2 ms | 3,423 ms | 1,102 ms |
| Latency đầu-cuối P95 | < 3 ms | 8,000 ms | < 3 ms | 5,105 ms | 3,994 ms |

## 3. Bộ 24 câu mới (kiểm tra không overfit, viết trước khi gọi v2)

`backend/app/features/request_parser/evaluation/dataset_vi_fresh_24.json`: tạo lúc 2026-12-12T07:10:28Z, SHA-256 `f016c86f2cf298dd…`. Nội dung **không đổi** kể từ khi tạo. Nhãn theo cùng quy ước với bộ 48 câu và không được sửa sau khi xem output.

| Metric | Rule parser (offline) | v1: luôn gọi AI (lần đo trước) | v2: AI thô + schema | v2: luôn gọi AI + merge/guardrail | v2: chỉ gọi AI khi rule kém tự tin |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Exact-context | 62.5% | 62.5% | 91.7% | 91.7% | 75.0% |
| Mode accuracy | 91.7% | 87.5% | 100.0% | 100.0% | 95.8% |
| — mode nhóm `direct` | 75.0% | 100.0% | 100.0% | 100.0% | 87.5% |
| — mode nhóm `recommendation` | 100.0% | 75.0% | 100.0% | 100.0% | 100.0% |
| — mode nhóm `ambiguous` | 100.0% | 87.5% | 100.0% | 100.0% | 100.0% |
| Field F1 | 91.8% | 93.8% | 96.3% | 98.2% | 93.8% |
| Hallucinated-field | 0.0% | 0.0% | 4.2% | 0.0% | 0.0% |
| Câu mơ hồ được hỏi lại (null + câu hỏi) | 8 | 7 | 8 | 8 | 8 |
| Tỷ lệ request có gọi AI | 0% | 100.0% | 0% | 100.0% | 37.5% |
| Fallback (trên tổng request) | — | 8.3% | — | 0.0% | 0.0% |
| Latency đầu-cuối mean | < 2 ms | 6,982 ms | < 2 ms | 2,878 ms | 965 ms |
| Latency đầu-cuối P95 | < 3 ms | 8,000 ms | < 3 ms | 4,276 ms | 3,127 ms |

## 4. Latency một lượt gọi AI (v1 so với v2)

Bộ 48 câu:

| Prompt | Số lượt | Mean | P95 | Completion token TB | Vượt 8 s | Lỗi |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `final01-parse-v1` | 48 | 8,549 ms | 13,507 ms | 171.1 | 21 | 0 |
| `final01-parse-v2` | 48 | 3,422 ms | 5,104 ms | 71.2 | 0 | 0 |

Bộ 24 câu mới:

| Prompt | Số lượt | Mean | P95 | Completion token TB | Vượt 8 s | Lỗi |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `final01-parse-v1` | 24 | 6,985 ms | 8,014 ms | 168.9 | 2 | 0 |
| `final01-parse-v2` | 24 | 2,877 ms | 4,275 ms | 58.7 | 0 | 0 |

## 5. Phân tích và lựa chọn chính sách mặc định

**Đã cải thiện được gì:**

- **Tốc độ:** output giảm từ khoảng 170 xuống 60–70 completion token/lượt. Một lượt gọi giảm từ 8,5 s xuống **3,4 s** (P95 13,5 s → 5,1 s). **Không còn lượt nào vượt timeout 8 s** (trước đây 21/48), nên fallback do timeout giảm từ 43,75% xuống 0%.
- **Câu mơ hồ:** v1 tự đoán `recommendation` cho 8/16 câu mơ hồ. Với v2, AI thô đúng mode ở 15/16 câu mơ hồ của bộ 48 và 8/8 câu mơ hồ của bộ mới, đều kèm câu hỏi làm rõ.
- **Trên bộ 24 câu mới (bằng chứng không thiên lệch):** exact-context tăng từ 62,5% (rule) và 62,5% (v1) lên **91,7%** với `v2_always`. Rule parser trượt ở các tên món ngoài từ điển (`hủ tiếu Nam Vang`, `lẩu gà lá é`, `cơm gà xối mỡ`, `bò kho`, "khuya" → `late-night`); AI v2 lấy đúng các trường này.
- **Hallucination sau guardrail vẫn bằng 0.** AI thô v2 có 4 lượt tự gắn `isColdStartCandidate = true` sai (R01, A07, R16, FR04). Guardrail cold-start đã chặn cả 4.

**Lỗi mới / còn lại của v2:**

| Câu | Lỗi | Nguyên nhân |
| :--- | :--- | :--- |
| R08, R09 | `recommendation` → `null` | Prompt v2 quá chặt với câu chỉ có dịp ăn/khẩu vị mà không có lời "gợi ý". AI hỏi lại dù câu đã đủ ý. Hỏi lại là hướng an toàn, nhưng vẫn tính là sai. |
| R16 | `recommendation` → `null` | AI không gắn `occasion` mà tự bật cold-start, nên guardrail G1 không thấy bằng chứng và chuyển sang hỏi lại. |
| R12 | `query = "món nước"`, `mode = direct` | AI vẫn hiểu nhóm món là một món cụ thể (lỗi này có từ v1). |
| D15 | `direct` → `recommendation`, `cuisines = mon-nuoc` | AI coi "hải sản" là nhóm món chứ không phải món. |
| D16, FD02 | `query` dài hơn nhãn (`phá lấu bò bánh mì`, `bánh cuốn nóng`) | Merge ưu tiên query dài hơn của AI. Cách hiểu của AI hợp lý nhưng lệch nhãn. |
| FR05 | `flavors` có thêm `co-mon-chay` | Rule parser tự thêm `co-mon-chay` khi gặp "chay". Nhãn câu mới không có giá trị này, trong khi R03 của bộ cũ lại có, nên đây là **nhãn không nhất quán**. Nhãn được giữ nguyên, không sửa theo output. |

**Vì sao `v2_gated` trên bộ 48 câu giống hệt rule?** Có 17/48 câu được gọi AI (rule confidence < 0.80), đều là câu mơ hồ và R16. Với các câu này, merge v2 + guardrail cho kết quả trùng rule parser, vì cả hai đều trả `null` + câu hỏi. Trên bộ mới, gating giúp FD03 ("bò kho" ngoài từ điển, rule confidence 0.42), nhưng bỏ lỡ 4 câu direct mà rule **tự tin nhưng sai** (confidence 0.85–0.92).

**Chọn mặc định (giải thích được khi vấn đáp):**

| Chính sách | Bộ 48 (exact) | Bộ mới 24 (exact) | Latency TB | Nhận xét |
| :--- | :---: | :---: | :---: | :--- |
| rule | 95,8% | 62,5% | < 2 ms | Tốt trên câu theo từ điển, yếu với món lạ |
| v1 luôn gọi AI | 83,3% | 62,5% | 7,5 s | Kém hơn rule ở cả hai bộ |
| **v2 gated (mặc định mới)** | **95,8%** | **75,0%** | **khoảng 1,0 s** | **Không kém rule ở bộ nào**; chỉ gọi AI cho khoảng 35–38% request |
| v2 luôn gọi AI | 87,5% | 91,7% | khoảng 3 s | Tốt nhất với câu mới, nhưng kém rule 8 điểm ở bộ cũ (R08, R09, R12, R16, D15) |

Mặc định trong code là `AI_PARSER_POLICY=gated` với prompt `final01-parse-v2`, vì đây là chính sách duy nhất **không kém rule parser trên cả hai bộ**, đồng thời giảm latency trung bình từ 7,5 s xuống khoảng 1 s. `AI_PARSER_POLICY=always` vẫn có sẵn khi người dùng hay nhập món ngoài từ điển. Muốn bật mặc định chính sách này thì cần sửa lỗi over-clarify (R08/R09) trước, rồi đo trên **một bộ câu mới khác**: bộ 24 câu này đã được dùng để so sánh nên không còn là holdout sạch.

**Giới hạn:** bộ 48 câu đã được dùng để thiết kế v2, nên kết quả trên bộ này mang tính lạc quan. Bộ mới chỉ có 24 câu, do cùng nhóm viết và cùng quy ước, nên mỗi câu chiếm khoảng 4 điểm %. Mỗi câu chỉ gọi AI một lần.

## Phụ lục: tái lập

- `raw_runs.jsonl`: mọi lượt gọi live của vòng này (đã xoá secret, không lưu header). `summary.json`: metric và chấm điểm từng câu cho cả 5 cột.
- Tính lại không gọi API: `cd backend && python -m app.features.request_parser.evaluation.live_faculty_eval_v2 --report-only`.
