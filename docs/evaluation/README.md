# Final feature evaluation artifacts

Thư mục này gom các benchmark có thể tái lập của phiên bản cuối kỳ. Số liệu được lấy từ artifact do owner commit hoặc được chạy lại bằng chính dataset/script đã merge; không suy diễn từ ảnh demo.

| Task | Owner | Dataset | Báo cáo |
|---|---|---|---|
| FINAL-01 — Conversational Request Parser | Nguyễn Trọng Trực | 48 câu tiếng Việt | [FINAL-01 detailed report](FINAL01_Conversational_Parser_Evaluation.md) |
| FINAL-03 — Menu OCR verification | Lê Đặng Nhựt Anh | 20 menu synthetic; 40 Tesseract stage runs | [FINAL-03 results](final-03-menu-ocr/README.md) |
| FINAL-04 — Review Overview và Review Reliability | Nguyễn Thiên Vũ | 84 review, 12 quán; dev/test 42/42 | [FINAL-04 results](final-04-review-reliability/README.md) |
| FINAL-05 — Recommendation weight tuning | Nguyễn Trọng Trực | 36 SearchContext; dev/test 24/12 | [Detailed report](FINAL05_Recommendation_Weight_Evaluation.md) · [Packaged results](final-05-recommendation-weights/README.md) |

Raw JSON được đặt cùng README của từng task. Dataset, script và code thuật toán gốc vẫn nằm trong `backend/app/features/.../evaluation` để tránh nhân đôi dữ liệu lớn.

