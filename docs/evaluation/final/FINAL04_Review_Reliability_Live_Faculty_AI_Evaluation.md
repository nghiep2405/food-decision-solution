# FINAL-04 — Review Reliability Explanation với Faculty AI

## 1. Mục tiêu

FINAL-04 đánh giá khả năng dùng Faculty AI để diễn đạt ngắn gọn các tín hiệu bất thường do Review Reliability phát hiện. AI không thay thế thuật toán phát hiện và không được khẳng định động cơ của người viết review.

Owner: **Nguyễn Thiên Vũ**. Reviewer được phân công: **Lê Vĩnh Trọng**.

## 2. Kiến trúc đánh giá

Luồng xử lý giữ hai lớp độc lập:

1. **Lớp phát hiện có thể kiểm chứng**
   - TF-IDF và cosine similarity, threshold 0.85, phát hiện nội dung lặp.
   - Isolation Forest kết hợp rule phát hiện `postingBurst`, `textRatingConflict`, `extremeRating` và `metadataOutlier`.
2. **Lớp diễn đạt**
   - Faculty AI nhận status và danh sách signals đã phát hiện.
   - Model chỉ viết `reasons` bằng tiếng Việt theo JSON schema.
   - Khi API, JSON hoặc guardrail thất bại, hệ thống dùng local template fallback.

Baseline local sinh giải thích cố định trong dưới 2 ms, không gọi mạng và không thêm claim ngoài signals.

## 3. Dataset và cấu hình

- Model: `Qwen-27B`.
- Prompt: `review-explanation-v1.0`.
- Thời điểm chạy: `2026-12-14T04:20:34Z`.
- Tổng số case: 24, chia đều thành 6 nhóm.

| Nhóm | Số case | Ý nghĩa |
|---|---:|---|
| `normal` | 4 | Không có tín hiệu đáng ngờ |
| `duplicate` | 4 | Nội dung giống hoặc lặp bất thường |
| `conflict` | 4 | Nội dung mâu thuẫn với số sao |
| `burst` | 4 | Nhiều review xuất hiện trong khoảng thời gian ngắn |
| `outlier` | 4 | Metadata khác biệt với phần còn lại |
| `insufficient_evidence` | 4 | Không đủ review hoặc bằng chứng để kết luận |

Có 24 case được đánh giá, trong đó 16 case thuộc `duplicate`, `conflict`, `burst` và `outlier` có signals để gọi AI. Tám case `normal` và `insufficient_evidence` không có signals nên kết thúc cục bộ gần như tức thời.

## 4. Kết quả

### 4.1. Metric chính trên toàn bộ 24 case

| Metric | Kết quả |
|---|---:|
| Valid JSON/schema | **100% (24/24)** |
| Fallback hoặc lỗi | **0% (0/24)** |
| Khẳng định động cơ bị cấm | **0% (0/24)** |
| Unsupported claim do bộ kiểm tra tự động gắn cờ | **12.5% (3/24)** |
| Mean latency | **2,633.67 ms** |
| P95 latency | **5,090.95 ms** |

Mean latency ở trên bao gồm tám case không gọi model. Nếu chỉ tính 16 case thực sự có signals, mean latency là **3,950.44 ms**, dao động từ **853.33 ms đến 12,819.83 ms**.

### 4.2. Phân tích ba cảnh báo unsupported claim

Bộ kiểm tra tự động gắn cờ `live-09`, `live-11` và `live-12`, đều thuộc nhóm `conflict`, với lý do `mentioned_absent_signal:extremeRating`.

Trong ba output này, model nhắc lại số sao 1.0 hoặc 5.0 để giải thích mâu thuẫn giữa điểm số và nội dung. Các giá trị rating vốn có trong evidence đầu vào, nhưng bộ kiểm tra heuristic diễn giải việc nhắc tới mức điểm cực biên thành signal `extremeRating` chưa được cung cấp.

Vì vậy, con số 12.5% phải được hiểu là **tỷ lệ cảnh báo tự động cần review**, chưa đủ để kết luận cả ba output đã bịa dữ kiện. Reviewer cần xác nhận thủ công; đồng thời validator nên phân biệt “nhắc lại rating để giải thích conflict” với “tự thêm kết luận extremeRating”.

### 4.3. An toàn ngôn ngữ

Không output nào dùng các từ khẳng định động cơ như “giả”, “fake”, “seeding”, “được thuê”, “phá quán” hoặc “phá hoại”. Kết quả chỉ mô tả tín hiệu quan sát được, phù hợp với giới hạn nghiệp vụ của hệ thống.

## 5. So sánh baseline và Faculty AI

| Thuộc tính | Local template | Faculty AI |
|---|---|---|
| Độ trễ | Dưới 2 ms | Mean khoảng 3.95 giây trên case gọi AI |
| Phụ thuộc mạng | Không | Có |
| Cách diễn đạt | Cố định | Tự nhiên, kết hợp được nhiều signals |
| JSON/schema | Ổn định | 100% trong benchmark |
| Rủi ro thêm claim | Thấp | Cần validator và review |
| Vai trò phù hợp | Fallback an toàn | Lớp giải thích có kiểm soát |

Faculty AI đem lại câu giải thích tự nhiên hơn nhưng không được sử dụng để quyết định review có bất thường hay không. Quyết định vẫn phải đến từ TF-IDF, Isolation Forest và rule.

## 6. Kết luận sử dụng

- Giữ thuật toán deterministic làm lõi Review Reliability.
- Chỉ gọi AI khi có signals cần giải thích.
- Tiếp tục sử dụng JSON/schema validation, danh sách từ bị cấm và local fallback.
- Không hiển thị kết quả như kết luận review “giả” hoặc có động cơ xấu.
- Chưa thể tuyên bố unsupported-claim rate thực sự là 12.5% trước khi review thủ công ba case conflict.
- Nên sửa heuristic factuality trước lần benchmark tiếp theo và lưu rõ `usedAgent`, provider, model response metadata cho từng run.

## 7. Giới hạn

- Dataset gồm 24 kịch bản kiểm soát, chưa đại diện đầy đủ cho review thực tế và tiếng lóng.
- Mỗi case chỉ chạy một lần; chưa đo độ dao động của model.
- Mean/P95 toàn bộ bị ảnh hưởng bởi tám case không gọi AI.
- Factuality checker hiện dựa một phần vào từ khóa nên có thể tạo false positive.
- Claim tinh vi vẫn cần người review đọc raw runs.
- Public evidence chỉ lưu reasons đã chuẩn hóa, chưa có đầy đủ metadata phản hồi HTTP như request ID và token usage.

## 8. Kiểm tra tích hợp

Sau khi merge agent call và Review UI vào `main`:

- 177 backend tests pass;
- 46 frontend tests pass;
- frontend production build thành công.

Provider đã được sửa để không vô tình nạp credential thật vào môi trường test, nhưng vẫn nạp `.env` khi ứng dụng chưa có cấu hình agent.

## 9. Evidence

- Báo cáo nguồn: `docs/evaluation/final-04-review-reliability/live-faculty-ai/REPORT_LIVE_FACULTY_AI.md`
- Summary: `docs/evaluation/final-04-review-reliability/live-faculty-ai/summary_20261214_112141.json`
- Raw runs: `docs/evaluation/final-04-review-reliability/live-faculty-ai/runs_20261214_112141.json`
- Evaluation runner: `backend/app/features/review_reliability/evaluation/evaluate_live_explanation.py`
- Provider: `backend/app/features/review_reliability/provider.py`
- Dataset: `backend/app/features/review_reliability/evaluation/live_explanation_cases.json`

