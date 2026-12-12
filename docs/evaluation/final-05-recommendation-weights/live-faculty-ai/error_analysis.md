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
