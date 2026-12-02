# Báo cáo Đánh giá Conversational Request Parser (`FINAL-01`)

- **Owner:** Nguyễn Trọng Trực (`25127535`)
- **Reviewer:** Nguyễn An Nghiệp
- **Dataset:** `backend/app/features/request_parser/evaluation/dataset_vi_45.json` (**48 câu tiếng Việt** cân bằng 3 nhóm: `direct`, `recommendation`, `ambiguous`)
- **Prompt Version:** `final01-parse-v1`
- **Parser Engine:** `fake-request-parser-v1 / rule-parser-vi-v1`

---

## 1. Bảng Tổng hợp Chỉ số Đánh giá

| Metric | Kết quả | Mục tiêu Acceptance (`FINAL-01`) |
| :--- | :---: | :--- |
| **Mode Classification Accuracy (Tổng)** | **97.92%** | Phân biệt rõ Direct / Recommendation / Ambiguous |
| — Độ chính xác nhóm `direct` | **100.00%** | Yêu cầu có `query` món ăn xác định |
| — Độ chính xác nhóm `recommendation` | **93.75%** | Gồm cả sở thích, câu phủ định và Cold-start |
| — Độ chính xác nhóm `ambiguous` (`mode=null`) | **100.00%** | Không tự đoán mode; sinh câu hỏi làm rõ |
| **Field-level Precision** | **99.46%** | Trích xuất chính xác trường cho phép |
| **Field-level Recall** | **98.40%** | Bao phủ đầy đủ thông tin người dùng nêu |
| **Field-level F1** | **98.93%** | Cân bằng Precision & Recall |
| **Exact-Context Match Rate** | **95.83%** | Khớp toàn bộ mode + mọi trường mục tiêu |
| **Hallucinated-Field Rate** | **0.00%** | **0.00%** (Không bịa GPS, restaurantId, giá, consent, cold-start) |
| **Latency trung bình / P95** | **0.565 ms / 0.629 ms** | Đáp ứng tức thì trên UI |

---

## 2. Phân tích Lỗi / Các trường hợp lệch chi tiết

| ID | Nhóm | Câu đầu vào | Mode (Expected → Pred) | Chi tiết lệch (nếu có) |
| :--- | :---: | :--- | :---: | :--- |
| `D16` | `direct` | Kiếm chỗ ăn phá lấu bò bánh mì gần trường buổi xế chiều tầm 45 cành | `direct` → `direct` | query(exp=pha lau bo, pred=banh mi), perPersonBudget(exp=45000, pred=None) |
| `R16` | `recommendation` | Mới lĩnh lương muốn tự thưởng bữa tối sang chảnh một chút ở trung tâm | `recommendation` → `None` | mode(exp=recommendation, pred=None), occasion(exp=gap-go-lich-su, pred=None) |

---

## 3. Giới hạn Trung thực & Guardrails Đã Kiểm chứng

1. **Không tự đoán khi mơ hồ (`P0-03`):** Các câu vừa nêu món cụ thể vừa hỏi gợi ý mở (*"Có thể ăn phở bò hoặc gợi ý món khác..."*), câu phân vân 2 món (*"bún bò Huế hay cơm tấm"*), hoặc câu chỉ nêu điều kiện phủ định (*"Không ăn cay, không ăn bún bò"*) đều trả `mode = null` và sinh 1–2 câu hỏi làm rõ (`clarificationQuestions`).
2. **Xử lý phủ định an toàn:** Từ khóa món ăn nằm sau *"không ăn / ngán / đừng gợi ý / tránh"* được tách vào `negatedTerms`, tuyệt đối không bị gán nhầm vào `query`.
3. **Cold-start minh bạch (`P0-04`):** Chỉ đánh dấu `isColdStartCandidate = true` khi người dùng chủ động nói *"chưa có ưu tiên / ăn gì cũng được / người mới"*; không biến trường bị thiếu thành cold-start âm thầm.
4. **Zero Hallucination cho dữ liệu nhạy cảm:** Mọi trường `lat`, `lng`, `userLocation`, `restaurantId`, `menu`, `consent` nếu do LLM sinh thừa đều bị `sanitize_and_validate_agent_output()` loại bỏ hoàn toàn trước khi trả về Frontend.
