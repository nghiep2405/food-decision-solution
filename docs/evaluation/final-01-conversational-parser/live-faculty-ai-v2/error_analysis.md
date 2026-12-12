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
