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
