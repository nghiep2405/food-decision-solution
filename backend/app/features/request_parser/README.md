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

## 5. Vòng cải thiện v2 (12/12, đo bằng Faculty AI thật)
- **Prompt mặc định:** `final01-parse-v2`: output chỉ gồm trường có giá trị, `max_tokens=220`, `temperature=0`, ghi rõ quy ước nhãn và 4 ví dụ few-shot. Có thể quay lại v1 bằng `AI_PARSER_PROMPT_VERSION=final01-parse-v1`.
- **Chính sách gọi AI:** `AI_PARSER_POLICY=gated` (mặc định). Chỉ gọi AI khi rule parser có confidence < 0.80; `always` thì gọi AI cho mọi câu.
- **Merge v2** (`merge_agent_with_rule_v2`): các trường số, khu vực, giờ lấy từ rule parser trước; `query` lấy bản AI khi cụ thể hơn; `negatedTerms` lấy hợp của cả hai. Guardrail G1–G3 ép hỏi lại khi recommendation không có bằng chứng, khi câu phân vân giữa nhiều lựa chọn, hoặc khi direct không có món.
- Lỗi schema từ AI giờ cũng fallback về rule parser (trước đây có thể gây HTTP 500).
- Báo cáo: `docs/evaluation/final-01-conversational-parser/live-faculty-ai-v2/REPORT.md`. Bộ câu mới: `evaluation/dataset_vi_fresh_24.json`.
