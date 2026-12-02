# Feature: Conversational Request Parser (`FINAL-01`)

- **Owner:** Nguyễn Trọng Trực (`25127535`)
- **Reviewer:** Nguyễn An Nghiệp
- **Endpoint:** `POST /api/v1/requests/parse`
- **Prompt Version:** `final01-parse-v1`
- **Rule Fallback Version:** `rule-parser-vi-v1`

## 1. Mục tiêu
Chuyển đổi câu yêu cầu tiếng Việt tự nhiên thành bản nháp [`ParsedRequestDraft`](../../data/contracts.py) để người dùng xem lại, chỉnh sửa và xác nhận trước khi tạo `SearchContext` cuối gửi tới `POST /api/v1/recommendations/detailed`.

## 2. Bảng quyết định phân loại Mode (`P0-03`)
1. **`direct`**: Người dùng nêu rõ món ăn/loại món cụ thể cần tìm quán bán món đó.
2. **`recommendation`**: Người dùng hỏi "ăn gì / gợi ý giúp", mô tả ẩm thực/khẩu vị/dịp ăn mà chưa chốt món bắt buộc, hoặc chủ động xác nhận chưa có ưu tiên (`isColdStartCandidate = true`).
3. **`null` (cần làm rõ)**: Câu mơ hồ, câu phủ định chưa có đích hoặc trộn lẫn món cụ thể với lời hỏi gợi ý mở. Hệ thống trả tối đa 1–3 câu hỏi trong `clarificationQuestions`.

## 3. Guardrails
- Không bao giờ tự sinh tọa độ GPS, `restaurantId`, thực đơn, giá món hoặc bất kỳ cờ `consent` nào.
- Món nằm trong mệnh đề phủ định ("không ăn cay", "ngán bún bò") được đưa vào `negatedTerms` và không bao giờ điền vào `query`.
- Khi AI API thiếu key hoặc lỗi, hệ thống tự động fallback sang bộ phân tích quy tắc tiếng Việt (`rule-parser-vi-v1`) và vẫn lưu truy vết vào bảng `request_parse_runs`.

## 4. Kiểm thử & Đánh giá
```bash
./.venv/bin/pytest -v tests/test_request_parser.py
./.venv/bin/python -m app.features.request_parser.evaluation.evaluate_parser
```
