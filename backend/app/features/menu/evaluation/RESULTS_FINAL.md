# FINAL-03 — OCR Evaluation Report

Trạng thái: chưa chạy Faculty AI thật, chưa đo thời gian sửa tay; chưa có kết luận default.

- Dataset: final03_synthetic_v1, 20 ảnh × 4 cấu hình; 5 dev, 15 test.
- Ground truth: nhãn được soạn trước khi render ảnh; GROUND_TRUTH_REVIEW.md ghi nhận 20/20 ảnh đã đối chiếu ngày 28/11/2026. Bản vá chỉ sửa dấu phẩy, không đổi nhãn hay split.
- Model / prompt hash / Tesseract version: lấy từ manifest sau khi chạy.

## Offline baseline

Tham chiếu `docs/evaluation/final-03-menu-ocr/TESSERACT_PRELIMINARY_REPORT.md` và `TESSERACT_STAGE_RESULTS.json` (giữ nguyên).
Trên toàn bộ 20 ảnh, common target: name presence recall full/crop = 79.63%/79.63%, price token recall = 77.78%/87.96%, mean latency = 320.97/319.57 ms. Đây chỉ là Tesseract-stage, không phải normalized menu; không trừ trực tiếp các metric khác định nghĩa.

## Live Faculty AI — bảng kết quả test (common target)

| Metric | visual-full | visual-crop | text-full | text-crop |
|---|---|---|---|---|
| Lượt đã chạy / 15 | — | — | — | — |
| Dish precision | — | — | — | — |
| Dish recall | — | — | — | — |
| Dish F1 | — | — | — | — |
| Exact-price accuracy | — | — | — | — |
| Valid-JSON rate | — | — | — | — |
| Success rate | — | — | — | — |
| P95 latency (ms) | — | — | — | — |
| Lượt lỗi / thiếu | — | — | — | — |
| Fallback runs | — | — | — | — |
| Mean latency (ms) | — | — | — | — |
| Lượt sửa tay đã đo | — | — | — | — |
| Mean correction count | — | — | — | — |
| Mean correction time (s) | — | — | — | — |

Điền từ summary.json (test, common_target và các metric còn lại cấp cấu hình). Báo riêng dev, scope, by_group; ghi ảnh lỗi, nguyên nhân, giới hạn và evidence. Chỉ kết luận sau khi đủ dữ liệu.

## Chênh lệch và lỗi

- Dev: chưa chạy; điền metric và lý do chốt default/fallback trước khi xem holdout.
- Holdout: chưa chạy; điền metric xác nhận, phân tích theo nhóm ảnh, sai tên/giá, hallucination, lỗi JSON, timeout/quota và fallback.
- So với offline: chỉ so trực tiếp chỉ số cùng định nghĩa/phạm vi; phân biệt latency Tesseract-stage với end-to-end.
- Manual review: chưa thực hiện; điền correction_count/correction_seconds đo thật, không suy diễn.
- Evidence: `docs/evaluation/final-03-menu-ocr/live-faculty-ai/` (manifest, summary, runs, manual_review.csv). Chỉ bàn giao output đã rà soát secret.
- P95 dùng nearest-rank, tính cả lượt lỗi đã thực hiện; báo riêng các lượt chưa chạy. Benchmark không tự fallback giữa các cấu hình.
- Reviewer: Nguyễn Thiên Vũ — chưa xác nhận.

## Kết luận

- Default: chưa quyết định.
- Fallback: chưa quyết định.
- Giới hạn: ảnh synthetic, không đại diện cho ảnh thật; chỉ giá đơn VND, không đa biến thể; correction time offline không tương đương thao tác UI; 5 dev/15 test còn nhỏ.
