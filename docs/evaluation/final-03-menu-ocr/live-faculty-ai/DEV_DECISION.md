# FINAL-03 — Đánh giá tập dev và lựa chọn phương pháp OCR trước khi chạy holdout

**Minh chứng:** Tại thời điểm phân tích, đã hoàn thành 20/20 lượt chạy trên tập dev (5 ảnh × 4 cấu hình), chưa chạy 60 lượt trên tập holdout (0/60). Sử dụng model `Qwen-27B`, phiên bản prompt `visual-v1`/`text-v1`, Tesseract `5.4.0.20240606` với ngôn ngữ `vie+eng`. Hash của cả 20 ảnh trong manifest đều khớp với file ZIP nhánh main đã cung cấp trước đó. File `summary.json` gửi riêng có nội dung khớp với file summary trong ZIP kết quả.

## 1. Kết quả đánh giá trên tập dev

| Cấu hình | F1 (scope) | Độ chính xác giá (scope) | F1 (common target) | Độ chính xác giá (common target) | Mean latency (ms) | P95 latency (ms) |
|---|---:|---:|---:|---:|---:|---:|
| visual-full | 0.9667 | 0.9667 | 0.9630 | 0.9630 | 29491.75 | 29909.64 |
| visual-crop | 0.9630 | 0.9630 | 0.9630 | 0.9630 | 26610.17 | 29791.43 |
| text-full | 0.9333 | 0.8000 | 0.9259 | 0.7778 | 28951.85 | 30085.23 |
| text-crop | 0.9259 | 0.8889 | 0.9259 | 0.8889 | 26198.31 | 29301.47 |

Cả 4 cấu hình đều có 5/5 lượt chạy thành công, tỷ lệ JSON hợp lệ và tỷ lệ chuẩn hóa thành công đều đạt 100%. Không ghi nhận lỗi API hoặc lượt fallback nào.

## 2. Phân tích lỗi (có AI hỗ trợ, chưa đo thời gian sửa thủ công)

Đối chiếu toàn bộ 20 kết quả đã chuẩn hóa với tên món và giá tiền kỳ vọng, đồng thời kiểm tra 5 ảnh dev gốc. Số trường cần sửa trong bảng dưới đây được ước tính theo quy ước mỗi lần sửa tên món hoặc giá tiền được tính là một lần sửa. Đây không phải số thao tác thực tế được ghi nhận trên giao diện người dùng.

| Ảnh | Cấu hình | Sai lệch cần sửa (OCR → Ground Truth) | Số trường cần sửa (ước tính) |
|---|---|---|---:|
| 05_multi-column | text-crop | Hu tiếu bò viên → Hủ tiếu bò viên | 1 |
| 09_rotated | visual-full | Phở nấm → Phở nạm | 1 |
| 09_rotated | text-full | Phở tai → Phở tái; Phở nam → Phở nạm; cả 6 giá tiền đều là `null` | 8 |
| 09_rotated | text-crop | Phở nấm → Phở nạm; giá Quẩy 40.000đ → 10.000đ | 2 |
| 13_low-light | visual-crop | Cháo thịt băm → Cháo thịt bằm (biến thể cách viết, bị trừ điểm khi so khớp chính xác) | 1 |

15 kết quả dev còn lại không có sai lệch về tên món và giá tiền khi so khớp chính xác với Ground Truth trong phạm vi tương ứng.

Văn bản OCR thô của cấu hình `text-full` trên ảnh bị xoay có tên món nhưng không có giá tiền, phù hợp với nhận định rằng lỗi phát sinh ở bước trích xuất văn bản trước khi chuẩn hóa bằng Faculty AI.

Chưa ghi nhận thời gian sửa thực tế của người dùng; file `manual_review.csv` vẫn chưa có dữ liệu. Không sử dụng số trường cần sửa ước tính thay cho correction count đo thực tế và không tự đặt số liệu correction time.

## 3. Đề xuất lựa chọn Default/Fallback trước khi chạy holdout

- **Default khi nhận diện toàn bộ menu: `visual-full`.** Cấu hình đạt F1-score và độ chính xác giá cao nhất trên phạm vi toàn ảnh (96,67%).
- **Khi người dùng chọn vùng ảnh: `visual-crop`.** Độ chính xác trên cùng vùng mục tiêu (common target) ngang với `visual-full` (96,30%), trong khi thời gian xử lý trung bình thấp hơn 2,88 giây. Cấu hình này không thay thế việc nhận diện toàn bộ menu.
- **Fallback khi Visual AI xử lý thất bại: Text Pipeline.** Sử dụng `text-full` cho toàn ảnh và `text-crop` cho vùng được chọn. Yêu cầu người dùng xác minh kết quả; giá tiền bị thiếu phải giữ nguyên `null`. `text-crop` có độ chính xác giá trên cùng vùng mục tiêu cao hơn `text-full`, nhưng không thể thay thế cấu hình nhận diện toàn ảnh.
- Nếu cả hai phương pháp đều thất bại hoặc thiếu trường dữ liệu, yêu cầu người dùng cung cấp ảnh rõ hơn hoặc sửa thủ công. Chính sách fallback tự động chưa được thực thi trong các lượt benchmark này. Đây là đề xuất, không phải kết quả đo hiệu quả fallback thực tế.

## 4. Nguyên tắc đánh giá holdout và giới hạn

Tập holdout chỉ được sử dụng để xác nhận lựa chọn đã đưa ra trên tập dev, không điều chỉnh phương pháp dựa trên 15 ảnh test. Người phụ trách cần xác nhận lựa chọn và thực hiện manual review có đo thời gian thực tế trên tập dev và ít nhất toàn bộ holdout của cấu hình được đề xuất.

Giữ tất cả lượt thất bại trong mẫu số khi tính metric. Hiện chưa có số liệu đo chi phí API. Bộ dữ liệu tổng hợp (synthetic) và số lượng chỉ 5 ảnh dev là những giới hạn đối với khả năng khái quát hóa kết quả.

**Trạng thái xác nhận của người phụ trách:** Chưa xác nhận.
