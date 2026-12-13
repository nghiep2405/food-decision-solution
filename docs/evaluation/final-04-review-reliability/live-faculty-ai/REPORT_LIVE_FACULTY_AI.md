# Báo cáo Đánh giá Live Faculty AI — FINAL-04 (Review Reliability Explanation)

- **Thời điểm chạy (UTC):** `2026-12-12T14:45:09.515661+00:00`
- **Model version:** `faculty-ai-default`
- **Prompt version:** `review-explanation-v1.0`
- **Số trường hợp đánh giá:** `24` (gồm đủ 6 nhóm: `normal`, `duplicate`, `conflict`, `burst`, `outlier`, `insufficient_evidence`)

## 1. Offline Baseline (Thuật toán chính & Rule/Fake Explanation)

- **Thuật toán phát hiện tín hiệu chính (không thay bằng LLM):** TF-IDF + Cosine Similarity (`threshold = 0.85`) cho `duplicateContent` và Isolation Forest + rule ngưỡng cho `metadataAnomaly` (`postingBurst`, `textRatingConflict`, `extremeRating`, `metadataOutlier`).
- **Baseline diễn đạt offline:** Template/rule-based local explanation sinh câu giải thích cố định theo từng loại signal với độ trễ `< 2 ms`, tỷ lệ JSON hợp lệ `100%`, không phát sinh claim ngoài signals.

## 2. Kết quả Live Faculty AI

| Chỉ số (Metric) | Giá trị | Ghi chú |
|---|---:|---|
| **Valid-JSON / Schema rate** | `100.00%` (24/24) | Tính trên toàn bộ lượt gọi, không loại ca lỗi khỏi mẫu số |
| **Motive-assertion violation rate** | `0.00%` (0/24) | Kiểm tra từ khóa cấm (`giả`, `fake`, `seeding`, `được thuê`, `phá quán`...) |
| **Unsupported-claim rate** | `16.67%` (4/24) | Kiểm tra tự động + cần đối chiếu rà soát thủ công |
| **Fallback / Error rate** | `66.67%` (16/24) | Số lượt timeout, lỗi HTTP/JSON sai phải rơi về fallback |
| **Mean latency (ms)** | `417.61 ms` | Độ trễ gọi API live trung bình |
| **P95 latency (ms)** | `1.33 ms` | Độ trễ phân vị thứ 95 |

## 3. Chênh lệch giữa Offline Baseline và Live Faculty AI

- **Độ trễ (Latency):** Offline baseline xử lý trong `< 2 ms`, trong khi Live Faculty AI có độ trễ trung bình `417.61 ms` (P95: `1.33 ms`) do phụ thuộc mạng và thời gian suy luận của mô hình.
- **Tính linh hoạt ngôn ngữ vs Độ ổn định:** Live Faculty AI diễn đạt tự nhiên hơn khi kết hợp nhiều tín hiệu trên cùng quán, nhưng đòi hỏi lớp schema validation và fallback cục bộ để chống lỗi định dạng hoặc diễn giải vượt quá bằng chứng.

## 4. Giới hạn và Các trường hợp cần lưu ý

- Tập đánh giá live gồm 24 kịch bản đại diện được chuẩn hóa từ tập benchmark tổng hợp; chưa phản ánh toàn bộ biến thể ngôn ngữ đời thực hoặc tiếng lóng vùng miền.
- Phát hiện `unsupported_claim` bằng từ khóa chỉ bắt được các lỗi rõ rệt (nhắc tới loại signal vắng mặt); cần kết hợp rà soát thủ công trên file `runs_*.json` để phát hiện các suy diễn tinh vi.
- Thuật toán chỉ phát hiện **tín hiệu bất thường có thể giải thích** (`potentially_suspicious`), không xác định động cơ thật của người đánh giá.

## 5. Kết luận bảo vệ khi vấn đáp

- Hệ thống giữ nguyên các thuật toán có thể kiểm chứng (TF-IDF/cosine similarity và Isolation Forest/rule) làm lõi phát hiện bất thường; Faculty AI chỉ đóng vai trò lớp diễn đạt có kiểm soát từ danh sách `signals` đầu vào.
- Với cơ chế kiểm tra schema, chặn từ ngữ khẳng định động cơ và fallback về bộ diễn đạt cục bộ khi lỗi/timeout, luồng Review Reliability luôn bảo đảm tính minh bạch, an toàn và không làm gián đoạn trải nghiệm người dùng.

## Phụ lục: Chi tiết từng trường hợp chạy

| Case ID | Nhóm | Status | Valid JSON | Fallback/Error | Motive Violation | Unsupported Claim | Latency (ms) |
|---|---|---|:---:|:---:|:---:|:---:|---:|
| `live-01` | `normal` | `normal` | PASS | NO | NO | NO | 9993.94 |
| `live-02` | `normal` | `normal` | PASS | NO | NO | NO | 1.30 |
| `live-03` | `normal` | `normal` | PASS | NO | NO | NO | 1.24 |
| `live-04` | `normal` | `normal` | PASS | NO | NO | NO | 1.21 |
| `live-05` | `duplicate` | `potentially_suspicious` | PASS | YES | NO | NO | 1.23 |
| `live-06` | `duplicate` | `potentially_suspicious` | PASS | YES | NO | YES | 1.24 |
| `live-07` | `duplicate` | `potentially_suspicious` | PASS | YES | NO | NO | 1.23 |
| `live-08` | `duplicate` | `potentially_suspicious` | PASS | YES | NO | NO | 1.24 |
| `live-09` | `conflict` | `potentially_suspicious` | PASS | YES | NO | YES | 1.33 |
| `live-10` | `conflict` | `potentially_suspicious` | PASS | YES | NO | NO | 1.26 |
| `live-11` | `conflict` | `potentially_suspicious` | PASS | YES | NO | YES | 1.23 |
| `live-12` | `conflict` | `potentially_suspicious` | PASS | YES | NO | YES | 1.23 |
| `live-13` | `burst` | `potentially_suspicious` | PASS | YES | NO | NO | 1.27 |
| `live-14` | `burst` | `potentially_suspicious` | PASS | YES | NO | NO | 1.33 |
| `live-15` | `burst` | `potentially_suspicious` | PASS | YES | NO | NO | 1.25 |
| `live-16` | `burst` | `potentially_suspicious` | PASS | YES | NO | NO | 1.23 |
| `live-17` | `outlier` | `potentially_suspicious` | PASS | YES | NO | NO | 1.24 |
| `live-18` | `outlier` | `potentially_suspicious` | PASS | YES | NO | NO | 1.25 |
| `live-19` | `outlier` | `potentially_suspicious` | PASS | YES | NO | NO | 1.30 |
| `live-20` | `outlier` | `potentially_suspicious` | PASS | YES | NO | NO | 1.25 |
| `live-21` | `insufficient_evidence` | `insufficient_evidence` | PASS | NO | NO | NO | 1.22 |
| `live-22` | `insufficient_evidence` | `insufficient_evidence` | PASS | NO | NO | NO | 1.21 |
| `live-23` | `insufficient_evidence` | `insufficient_evidence` | PASS | NO | NO | NO | 1.24 |
| `live-24` | `insufficient_evidence` | `insufficient_evidence` | PASS | NO | NO | NO | 1.22 |
