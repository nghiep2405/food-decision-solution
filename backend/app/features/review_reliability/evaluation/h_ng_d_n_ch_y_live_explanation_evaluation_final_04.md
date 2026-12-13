# Hướng dẫn chạy Đánh giá Live Faculty AI — FINAL-04

Thư mục `food-decision-solution/backend/app/features/review_reliability/evaluation/` chứa cả hai bộ đánh giá tách biệt (không ghi đè lẫn nhau):

1. **Offline Algorithm Baseline (`evaluate.py`, `review_eval_dataset.json`, `review_eval_dataset.csv`):** Đánh giá phân loại cảm xúc (3 lớp) và phát hiện 5 tín hiệu bất thường bằng TF-IDF/Cosine Similarity + Isolation Forest/Rule trên 84 review (42 `dev` / 42 `test`).
2. **Live Faculty AI Explanation (`evaluate_live_explanation.py`, `live_explanation_cases.json`):** Đánh giá phần sinh lời giải thích từ `signals` bằng Faculty AI thật trên 24 trường hợp đại diện (`normal`, `duplicate`, `conflict`, `burst`, `outlier`, `insufficient_evidence`).

---

## 1. Chuẩn bị môi trường trước khi chạy Live

1. Mở terminal tại `food-decision-solution/backend/` và kích hoạt virtual environment (`.venv`).
2. Cấu hình biến môi trường Faculty AI thật trong `.env` (không commit `.env`):
   - Bật provider Faculty AI thật (tắt chế độ fake/mock agent).
   - Xác nhận `FACULTY_AI_MODEL` và API key hợp lệ.
3. Kiểm tra hàm gọi trong `invoke_live_explanation_adapter()` của `evaluate_live_explanation.py` đã khớp với tên method sinh giải thích trong `app/features/review_reliability/service.py`.

---

## 2. Quy trình chạy chuẩn (Smoke Test -> Full Run)

### Bước 1: Chạy Smoke Test (3 trường hợp)
Kiểm tra kết nối API thật, định dạng JSON trả về và quota trước khi chạy toàn bộ:

```powershell
python -m app.features.review_reliability.evaluation.evaluate_live_explanation --limit 3
```

### Bước 2: Chạy toàn bộ 24 trường hợp đại diện
Chỉ chạy khi smoke test trả về JSON hợp lệ và ổn định:

```powershell
python -m app.features.review_reliability.evaluation.evaluate_live_explanation --model-version "<ten-model-thuc-te>" --prompt-version "review-explanation-v1.0"
```

Kết quả sẽ được lưu tự động vào:
`docs/evaluation/final-04-review-reliability/live-faculty-ai/` gồm:
- `summary_<timestamp>.json`
- `runs_<timestamp>.json`
- `REPORT_LIVE_FACULTY_AI.md`

---

## 3. Quy tắc kiểm tra trước khi gửi Reviewer (Lê Vĩnh Trọng)

- **Không loại ca lỗi khỏi mẫu số:** Nếu có lượt timeout, lỗi API hoặc JSON sai định dạng, giữ nguyên trong tổng số 24 case và báo cáo rõ trong `fallback_or_error_rate`.
- **Không chỉnh prompt/ngưỡng dựa trên kết quả chạy:** Giữ cố định 1 model version và 1 prompt version cho cả đợt benchmark.
- **Rà soát thủ công `runs_<timestamp>.json`:** Kiểm tra từng câu `final_reasons` xem có suy diễn nguyên nhân ngoài `signals` hay dùng từ khẳng định động cơ (`giả`, `fake`, `seeding`, `được thuê`, `phá quán`...) không; cập nhật lại nhận xét vào `REPORT_LIVE_FACULTY_AI.md` nếu cần.
- **Bảo mật:** Kiểm tra lại toàn bộ file trong `docs/evaluation/final-04-review-reliability/live-faculty-ai/` đảm bảo không chứa API key, token hay thông tin nhạy cảm trước khi commit.