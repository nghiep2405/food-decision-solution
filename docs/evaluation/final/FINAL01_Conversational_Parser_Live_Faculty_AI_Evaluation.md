# FINAL-01 — Conversational Request Parser với Faculty AI

## 1. Mục tiêu

FINAL-01 đánh giá khả năng chuyển yêu cầu ăn uống bằng tiếng Việt tự nhiên thành `SearchContext` có cấu trúc. Hệ thống phải nhận diện đúng mode, món ăn, ngân sách, khu vực, số người, thời gian, sở thích và điều kiện phủ định; khi câu còn mơ hồ, hệ thống phải hỏi lại thay vì tự suy diễn.


## 2. Thiết kế đánh giá

- Model Faculty AI: `Qwen-27B`, gateway `api-fit.hcmus.edu.vn`.
- Cấu hình: `temperature=0`, JSON output và schema validation.
- Gateway cache được tắt trong các lần chạy hợp lệ.
- Dataset chính: 48 câu đã có nhãn, giữ nguyên nhãn và split.
- Dataset kiểm tra bổ sung: 24 câu mới, tạo trước khi chạy prompt v2.
- Baseline: `rule-parser-vi-v1` qua `FakeRequestParserAgent`.
- So sánh: rule/fake, AI thô sau schema, kết quả sau merge/guardrail/fallback.

Số lượt chạy chính:

| Bộ chạy | Số live runs |
|---|---:|
| 48 câu với prompt v1 | 48 |
| 48 câu với prompt v2 | 48 |
| 24 câu mới với prompt v1 | 24 |
| 24 câu mới với prompt v2 | 24 |
| **Tổng** | **144** |

## 3. Kết quả prompt v1 trên 48 câu

| Metric | Rule/Fake | AI thô | Kết quả production, timeout 8 giây |
|---|---:|---:|---:|
| Mode accuracy | 97.92% | 81.25% | 95.83% |
| Field F1 | 98.93% | 93.15% | 97.05% |
| Exact-context | 95.83% | 50.00% | 83.33% |
| Hallucinated-field | 0.00% | 0.00% | 0.00% |
| Valid JSON/schema | — | 100.00% | — |
| Fallback | — | — | 43.75% |

Faculty AI v1 mất trung bình **8,549 ms**, P95 **13,507 ms**. Có 21/48 lượt vượt timeout production 8 giây, khiến kết quả cuối phụ thuộc nhiều vào rule fallback. Vì vậy v1 chưa phù hợp để gọi đồng bộ cho mọi request.

Hai trường hợp cũ `D16` và `R16` đã được phân tích riêng. AI hiểu được một số ngữ nghĩa mà rule bỏ sót, nhưng vẫn lệch quy ước nhãn ở cách chuẩn hóa tên món và khu vực “trung tâm”.

## 4. Cải tiến prompt v2 và gated policy

Vòng v2 thực hiện các thay đổi:

- rút gọn output và giảm `max_tokens`;
- bổ sung quy tắc cho câu mơ hồ, “trung tâm”, “gần đây” và điều kiện phủ định;
- merge theo hướng rule-first và dùng guardrail trước khi trả kết quả;
- mặc định chỉ gọi AI khi rule confidence dưới 0.80 (`AI_PARSER_POLICY=gated`);
- lỗi API, JSON hoặc schema đều quay về rule fallback an toàn.

### 4.1. Kết quả trên 48 câu cũ

| Chính sách | Exact-context | Mode accuracy | Field F1 | Hallucination | Mean latency đầu-cuối |
|---|---:|---:|---:|---:|---:|
| Rule | 95.8% | 97.9% | 98.9% | 0.0% | dưới 2 ms |
| v2 luôn gọi AI + guardrail | 87.5% | 89.6% | 98.7% | 0.0% | 3,423 ms |
| **v2 gated** | **95.8%** | **97.9%** | **98.9%** | **0.0%** | **1,102 ms** |

### 4.2. Kết quả trên 24 câu mới

| Chính sách | Exact-context | Mode accuracy | Field F1 | Hallucination | Mean latency đầu-cuối |
|---|---:|---:|---:|---:|---:|
| Rule | 62.5% | 91.7% | 91.8% | 0.0% | dưới 2 ms |
| v2 luôn gọi AI + guardrail | **91.7%** | **100.0%** | **98.2%** | 0.0% | 2,878 ms |
| **v2 gated** | **75.0%** | **95.8%** | **93.8%** | **0.0%** | **965 ms** |

Một lượt prompt v2 trên bộ 48 câu có mean latency **3,422 ms**, P95 **5,104 ms** và không còn lượt nào vượt timeout 8 giây. Gated policy chỉ gọi AI cho khoảng 35–38% request.

## 5. Kết luận sử dụng

- Chọn **`final01-parse-v2` với `AI_PARSER_POLICY=gated`** làm cấu hình mặc định.
- Rule parser xử lý nhanh các câu rõ ràng; Faculty AI bổ sung khả năng hiểu câu khó hoặc món ngoài từ điển.
- Luôn cho người dùng xem và sửa `SearchContext` trước khi tìm kiếm.
- Không tuyên bố AI luôn tốt hơn rule: v2 always tốt nhất trên bộ mới nhưng giảm độ chính xác trên bộ 48 câu cũ.
- Guardrail giữ hallucinated-field ở 0% trong kết quả cuối.

## 6. Giới hạn và phần còn lại

- Bộ 48 câu đã được dùng để phân tích lỗi và thiết kế v2, nên kết quả v2 trên bộ này mang tính lạc quan.
- Bộ mới chỉ có 24 câu và do cùng nhóm xây dựng; cần thêm dữ liệu người dùng thật.
- Mỗi câu chỉ gọi model một lần, chưa đo độ dao động qua nhiều lần chạy.
- `.env.example` chưa mô tả rõ `AI_PARSER_POLICY` và `AI_PARSER_PROMPT_VERSION`.
- Chưa có artifact xác nhận reviewer đã duyệt kết quả cuối.

## 7. Evidence

- V1 report: `docs/evaluation/final-01-conversational-parser/live-faculty-ai/REPORT.md`
- V1 raw runs: `docs/evaluation/final-01-conversational-parser/live-faculty-ai/raw_runs.jsonl`
- V2 report: `docs/evaluation/final-01-conversational-parser/live-faculty-ai-v2/REPORT.md`
- V2 raw runs: `docs/evaluation/final-01-conversational-parser/live-faculty-ai-v2/raw_runs.jsonl`
- V2 summary: `docs/evaluation/final-01-conversational-parser/live-faculty-ai-v2/summary.json`
- Error analysis: `docs/evaluation/final-01-conversational-parser/live-faculty-ai-v2/error_analysis.md`
- Evaluation code: `backend/app/features/request_parser/evaluation/live_faculty_eval_v2.py`

