# FINAL-03 — Menu OCR Verification với Faculty AI

## 1. Mục tiêu và phạm vi

Báo cáo này tổng hợp kết quả Nhựt Anh chạy lại hai phương pháp OCR bằng Faculty AI thật trên 20 ảnh menu:

- **Visual AI:** gửi trực tiếp ảnh menu cho mô hình đa phương thức.
- **Text Pipeline:** dùng Tesseract `vie+eng` nhận dạng chữ, sau đó gửi văn bản cho Faculty AI để chuẩn hóa menu.
- Mỗi phương pháp được thử ở hai chế độ **full image** và **cropped region**.
- Tổng cộng có **80 lượt chạy độc lập**: 20 ảnh × 4 cấu hình.
- Tập dữ liệu gồm **5 ảnh development** và **15 ảnh holdout**.

Mô hình được cấu hình là `Qwen-27B`; prompt sử dụng phiên bản `visual-v1` và `text-v1`.

## 2. Bằng chứng đã gọi Faculty AI thật

Các raw run thành công lưu phản hồi theo chuẩn OpenAI-compatible, gồm:

- `object = chat.completion`;
- mã phản hồi dạng `chatcmpl-*`;
- tên mô hình `Qwen-27B`;
- token usage và system fingerprint;
- thời gian xử lý thực tế khoảng 20–32 giây mỗi lượt.

Kết quả có **76 lượt thành công, 4 lượt lỗi và 0 lượt fallback**. Vì vậy, số liệu thành công trong báo cáo được tạo từ Faculty AI thật, không phải fake agent hoặc rule-based fallback.

## 3. Kết quả chính trên tập holdout

| Cấu hình | F1 trên common target | Độ chính xác giá | JSON/normalization hợp lệ | Thành công | Mean latency | P95 latency |
|---|---:|---:|---:|---:|---:|---:|
| Visual Full | 96.30% | 96.30% | 100% | 15/15 | 29,816.94 ms | 32,031.17 ms |
| Visual Crop | **97.53%** | **97.53%** | 100% | 15/15 | 26,971.33 ms | 31,821.25 ms |
| Text Full | 84.72% | 75.31% | 86.67% | 13/15 | 23,642.66 ms | 30,100.09 ms |
| Text Crop | 84.93% | 76.54% | 86.67% | 13/15 | 21,410.67 ms | 30,421.05 ms |

Khi tính trên toàn bộ 20 ảnh, F1 common target lần lượt là **96.30%**, **97.22%**, **86.87%** và **87.00%** cho Visual Full, Visual Crop, Text Full và Text Crop.

## 4. Lỗi và kiểm tra thủ công

Bốn lỗi đều thuộc Text Pipeline trên hai ảnh xoay `11_rotated` và `12_rotated`, ở cả chế độ full và crop. Nguyên nhân được ghi nhận là Tesseract không tạo được nội dung đầu vào hữu ích trước bước gọi AI; đây không phải lỗi quota, timeout hoặc JSON từ Faculty AI.

Toàn bộ **40/40 kết quả Visual AI** đã được kiểm tra thủ công:

| Cấu hình | Số kết quả review | Tổng chỉnh sửa | Trung bình chỉnh sửa | Trung bình thời gian review |
|---|---:|---:|---:|---:|
| Visual Full | 20 | 4 | 0.20 | 10.81 giây |
| Visual Crop | 20 | 2 | 0.10 | 7.75 giây |

Có một chênh lệch nhỏ cần xác nhận lại ở `13_low-light / visual-crop`: `Cháo thịt băm` và `Cháo thịt bằm`. Các kết quả Text Pipeline chưa được review thủ công đầy đủ.

## 5. Kết luận sử dụng

- Dùng **Visual Full** làm phương pháp mặc định khi người dùng tải toàn bộ ảnh menu. Quyết định này đã được chốt từ tập development trước khi xem holdout.
- Dùng **Visual Crop** khi người dùng chủ động chọn vùng menu; cấu hình này đạt kết quả holdout cao nhất và giảm công chỉnh sửa.
- Dùng **Text Full/Text Crop** làm phương án phụ tương ứng khi Visual AI không khả dụng, nhưng cần yêu cầu người dùng kiểm tra lại dữ liệu.
- Không thể kết luận về chi phí API từ benchmark này. Dataset còn nhỏ và có tính kiểm soát, nên chưa đại diện cho mọi ảnh menu ngoài thực tế.
- Benchmark chưa kiểm tra cơ chế tự động chuyển từ Visual sang Text khi lỗi; đây mới là chính sách fallback đề xuất.

## 6. Evidence kỹ thuật

- Báo cáo chi tiết: `backend/app/features/menu/evaluation/RESULTS_FINAL.md`
- Summary: `docs/evaluation/final-03-menu-ocr/live-faculty-ai/summary.json`
- Manifest: `docs/evaluation/final-03-menu-ocr/live-faculty-ai/manifest.json`
- Kết quả review: `docs/evaluation/final-03-menu-ocr/live-faculty-ai/manual_review.csv`
- 80 raw run: `docs/evaluation/final-03-menu-ocr/live-faculty-ai/runs/`
- Quyết định từ development set: `docs/evaluation/final-03-menu-ocr/live-faculty-ai/DEV_DECISION.md`

