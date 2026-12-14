# FINAL-03 — Báo cáo đánh giá OCR bằng Faculty AI thật

**Trạng thái:** Đã hoàn thành 80/80 lượt benchmark, 76 thành công, 4 lỗi; đã có manual review 40/40 lượt Visual; chờ đối chiếu một sai lệch dev và xác nhận reviewer. Không ghi đè kết quả offline.

## 1. Phạm vi và phương pháp

- Dataset `final03_synthetic_v1`: 20 ảnh synthetic, 5 dev, 15 holdout; 5 nhóm clear, multi-column, rotated, low-light, focus-region. Full có 120 món, crop có 108 món.
- Bốn cấu hình: Visual Full, Visual Crop, Text Pipeline Full, Text Pipeline Crop. Smoke test 4 lượt nằm trong 20 lượt dev, không tính lặp. Holdout 60 lượt.
- Model `Qwen-27B`, prompt `visual-v1` / `text-v1`, Tesseract `5.4.0.20240606`, `vie+eng`; thời điểm ghi nhận các lượt theo UTC từ 07/12/2026 13:10:59 đến 13:58:10. Hash dataset, benchmark và 20 ảnh khớp bản vá / main đã cung cấp. Hash source lưu ở manifest.
- Precision/recall/F1 tính trên tên món chuẩn hóa NFC, casefold và khoảng trắng; không bỏ dấu. Exact-price accuracy tính số món khớp tên và giá / số món kỳ vọng, không chỉ trên các món đã khớp. Scope dùng phạm vi riêng của full/crop; common target cùng dùng vùng crop, loại tên đã biết nằm ngoài vùng từ kết quả full.
- Lượt lỗi được giữ trong mẫu số; dự đoán rỗng. P95 theo nearest-rank, latency gồm cả lượt lỗi. `valid_json` là kiểm tra structured items trong capture; không khẳng định mọi lượt lỗi đều đã nhận JSON sai từ API. Benchmark không thực hiện fallback giữa các cấu hình.

## 2. Baseline offline (giữ nguyên)

Tham chiếu `RESULTS_PRELIMINARY.md` và `TESSERACT_STAGE_RESULTS.json` / báo cáo sơ bộ trong docs. Tesseract-stage 5.5.0, 40 lượt (20 full, 20 crop), không gọi Faculty AI.

| Split | Chế độ | Name presence recall | Price token recall | Mean latency (ms) |
|---|---|---:|---:|---:|
| all | full | 79.63% | 77.78% | 320.97 |
| all | crop | 79.63% | 87.96% | 319.57 |
| dev | full | 85.19% | 77.78% | 341.68 |
| dev | crop | 88.89% | 96.30% | 348.80 |
| test | full | 77.78% | 77.78% | 314.06 |
| test | crop | 76.54% | 85.19% | 309.83 |

Các chỉ số trên cùng common target nhưng khác định nghĩa với normalized-menu recall/price accuracy; không tính chênh lệch trực tiếp. Latency Tesseract-stage không gồm AI. Không có baseline Visual AI offline tương đương.

## 3. Live Faculty AI — tập dev (common target)

| Chỉ số | Visual Full | Visual Crop | Text Full | Text Crop |
|---|---:|---:|---:|---:|
| Precision | 96.30% | 96.30% | 92.59% | 92.59% |
| Recall | 96.30% | 96.30% | 92.59% | 92.59% |
| F1 | 96.30% | 96.30% | 92.59% | 92.59% |
| Exact-price accuracy | 96.30% | 96.30% | 77.78% | 88.89% |
| JSON hợp lệ | 100.00% | 100.00% | 100.00% | 100.00% |
| Chuẩn hóa thành công | 100.00% | 100.00% | 100.00% | 100.00% |
| Mean latency (ms) | 29491.75 | 26610.17 | 28951.85 | 26198.31 |
| P95 latency (ms) | 29909.64 | 29791.43 | 30085.23 | 29301.47 |
| Lượt đã chạy | 5 | 5 | 5 | 5 |
| Lượt lỗi | 0 | 0 | 0 | 0 |
| Lượt thiếu | 0 | 0 | 0 | 0 |
| Fallback | 0 | 0 | 0 | 0 |
| Manual review có đo | 5 | 5 | 0 | 0 |

### Quyết định trước holdout

Theo `DEV_DECISION.md`: Visual Full mặc định cho toàn ảnh, Visual Crop khi người dùng chọn vùng, Text Pipeline Full/Crop là dự phòng tương ứng khi Visual không khả dụng. Hai Visual cùng F1 và giá 96.30% trên common target dev; Visual Full có scope F1 96.67%, Visual Crop xử lý nhanh hơn 2.88 giây trung bình. Không bắt buộc crop khi người dùng muốn toàn ảnh. Quyết định dựa trên metric dev tại thời điểm trước holdout, khi chưa có thời gian sửa tay; số liệu manual review được bổ sung sau benchmark, không dùng để thay đổi quyết định. Không tune lại theo holdout.

## 4. Live Faculty AI — tập holdout (common target)

| Chỉ số | Visual Full | Visual Crop | Text Full | Text Crop |
|---|---:|---:|---:|---:|
| Precision | 96.30% | 97.53% | 96.83% | 95.38% |
| Recall | 96.30% | 97.53% | 75.31% | 76.54% |
| F1 | 96.30% | 97.53% | 84.72% | 84.93% |
| Exact-price accuracy | 96.30% | 97.53% | 75.31% | 76.54% |
| JSON hợp lệ | 100.00% | 100.00% | 86.67% | 86.67% |
| Chuẩn hóa thành công | 100.00% | 100.00% | 86.67% | 86.67% |
| Mean latency (ms) | 29816.94 | 26971.33 | 23642.66 | 21410.67 |
| P95 latency (ms) | 32031.17 | 31821.25 | 30100.09 | 30421.05 |
| Lượt đã chạy | 15 | 15 | 15 | 15 |
| Lượt lỗi | 0 | 0 | 2 | 2 |
| Lượt thiếu | 0 | 0 | 0 | 0 |
| Fallback | 0 | 0 | 0 | 0 |
| Manual review có đo | 15 | 15 | 0 | 0 |

### Holdout theo phạm vi riêng (scope)

| Chỉ số | Visual Full | Visual Crop | Text Full | Text Crop |
|---|---:|---:|---:|---:|
| Precision | 96.67% | 97.53% | 97.22% | 95.38% |
| Recall | 96.67% | 97.53% | 77.78% | 76.54% |
| F1 | 96.67% | 97.53% | 86.42% | 84.93% |
| Exact-price accuracy | 96.67% | 97.53% | 77.78% | 76.54% |
| JSON hợp lệ | 100.00% | 100.00% | 86.67% | 86.67% |
| Chuẩn hóa thành công | 100.00% | 100.00% | 86.67% | 86.67% |
| Mean latency (ms) | 29816.94 | 26971.33 | 23642.66 | 21410.67 |
| P95 latency (ms) | 32031.17 | 31821.25 | 30100.09 | 30421.05 |
| Lượt đã chạy | 15 | 15 | 15 | 15 |
| Lượt lỗi | 0 | 0 | 2 | 2 |
| Lượt thiếu | 0 | 0 | 0 | 0 |
| Fallback | 0 | 0 | 0 | 0 |
| Manual review có đo | 15 | 15 | 0 | 0 |

### Toàn bộ 20 ảnh (common target; mô tả, không dùng chọn default)

| Chỉ số | Visual Full | Visual Crop | Text Full | Text Crop |
|---|---:|---:|---:|---:|
| Precision | 96.30% | 97.22% | 95.56% | 94.57% |
| Recall | 96.30% | 97.22% | 79.63% | 80.56% |
| F1 | 96.30% | 97.22% | 86.87% | 87.00% |
| Exact-price accuracy | 96.30% | 97.22% | 75.93% | 79.63% |
| JSON hợp lệ | 100.00% | 100.00% | 90.00% | 90.00% |
| Chuẩn hóa thành công | 100.00% | 100.00% | 90.00% | 90.00% |
| Mean latency (ms) | 29735.64 | 26881.04 | 24969.96 | 22607.58 |
| P95 latency (ms) | 30322.49 | 31240.40 | 30085.23 | 29566.14 |
| Lượt đã chạy | 20 | 20 | 20 | 20 |
| Lượt lỗi | 0 | 0 | 2 | 2 |
| Lượt thiếu | 0 | 0 | 0 | 0 |
| Fallback | 0 | 0 | 0 | 0 |
| Manual review có đo | 20 | 20 | 0 | 0 |

## 5. Phân tích theo nhóm ảnh (all, common target)

| Nhóm | Visual Full F1 / giá | Visual Crop F1 / giá | Text Full F1 / giá | Text Crop F1 / giá |
|---|---:|---:|---:|---:|
| clear | 95.83% / 95.83% | 95.83% / 95.83% | 100.00% / 100.00% | 90.91% / 83.33% |
| focus-region | 100.00% / 100.00% | 100.00% / 100.00% | 100.00% / 100.00% | 91.67% / 91.67% |
| low-light | 95.83% / 95.83% | 95.83% / 95.83% | 100.00% / 100.00% | 100.00% / 100.00% |
| multi-column | 100.00% / 100.00% | 100.00% / 100.00% | 91.67% / 91.67% | 91.67% / 91.67% |
| rotated | 91.67% / 91.67% | 95.83% / 95.83% | 26.67% / 0.00% | 55.56% / 37.50% |

## 6. Lỗi và chênh lệch

- Holdout: Visual Full/Crop 15/15 thành công mỗi cấu hình, Text Full/Crop 13/15. Visual Crop F1 common target cao hơn Text Crop 12.60 điểm phần trăm; độ chính xác giá cao hơn 20.99 điểm. Visual Full F1 cao hơn Text Full 11.57 điểm; giá cao hơn 20.99 điểm. Đây là so sánh end-to-end cùng vùng.
- Text Full/Crop trên `11_rotated` và `12_rotated` đều lỗi `ValueError` (4 lượt, khoảng 0.35–0.38 giây, capture rỗng); baseline ghi nhận hai ảnh này cho raw text rỗng, nên lỗi trước bước AI là khả dĩ, chưa xác nhận nguyên nhân từ exception message. Không gán lỗi quota, timeout hoặc JSON provider sai khi không có evidence.
- Latency trung bình Text bị kéo xuống bởi các lỗi kết thúc sớm; không suy luận chi phí từ latency, không có đơn giá hoặc thống kê token đủ để so chi phí.

### Sai lệch tên và giá trên các lượt có output (đối chiếu tự động, độc lập với manual review)

| Split | Ảnh | Cấu hình | Thiếu tên theo ground truth | Tên thừa/sai | Giá sai trên tên khớp |
|---|---|---|---|---|---|
| test | 02_clear | text-crop | Bún chả, Bún mắm, Bún mọc, Nước sả | — | — |
| test | 03_clear | visual-crop | Cơm nấm | Cơm nắm | — |
| test | 03_clear | visual-full | Cơm nấm | Cơm nắm | — |
| dev | 05_multi-column | text-crop | Hủ tiếu bò viên | Hu tiếu bò viên | — |
| test | 06_multi-column | text-crop | Cao lầu | Cao lau | — |
| test | 06_multi-column | text-full | Cao lầu, Trà gừng | Cao lau, Tra gừng | — |
| dev | 09_rotated | text-crop | Phở nạm | Phở nấm | Quẩy: 40000 → 10000 |
| dev | 09_rotated | text-full | Phở nạm, Phở tái | Phở nam, Phở tai | Chanh muối: None → 20000; Phở bò viên: None → 55000; Phở gà: None → 50000; Quẩy: None → 10000 |
| dev | 09_rotated | visual-full | Phở nạm | Phở nấm | — |
| test | 10_rotated | text-crop | Bánh căn | Banh can | — |
| test | 10_rotated | text-full | Bánh căn, Bánh mì xíu mại, Bánh ướt lòng gà, Dâu tươi, Sữa nóng, Yaourt | — | — |
| test | 12_rotated | visual-crop | Cháo hàu | Cháo hào | — |
| test | 12_rotated | visual-full | Cháo hàu | Cháo hào | — |
| dev | 13_low-light | visual-crop | Cháo thịt bằm | Cháo thịt băm | — |
| test | 16_low-light | visual-full | Bánh hỏi | Bánh hủi | — |
| test | 18_focus-region | text-crop | Mì vịt tiềm | Mi vịt tiềm | — |

Tên ngoài ground truth có thể là lỗi chính tả hoặc nội dung không có bằng chứng, chưa đủ cơ sở khẳng định hallucination độc lập; bảng nêu các false positive theo phép so khớp tên. Không sửa ground truth để khớp OCR.

## 7. Manual review và giới hạn

Đã nhập CSV do người phụ trách xuất từ công cụ `MANUAL_REVIEW.html`: 80 dòng cấu hình–ảnh, trong đó 40 lượt Visual có cả correction_count và correction_seconds, 40 lượt Text Pipeline chưa review (để trống, không quy thành 0). Thời gian là thời gian đối chiếu và sửa trên công cụ offline, không phải latency API hay thời gian trên UI sản phẩm. Số thao tác được ghi theo người review; không thay thế bằng số lỗi tính tự động.

| Split | Cấu hình | Lượt đã review | Tổng thao tác sửa | Trung bình thao tác/lượt | Tổng thời gian (s) | Trung bình thời gian/lượt (s) | Lượt ghi 0 thao tác |
|---|---|---:|---:|---:|---:|---:|---:|
| Dev | Visual Full | 5 | 1 | 0.20 | 43.97 | 8.79 | 4 |
| Dev | Visual Crop | 5 | 0 | 0.00 | 33.89 | 6.78 | 5 |
| Holdout | Visual Full | 15 | 3 | 0.20 | 172.18 | 11.48 | 12 |
| Holdout | Visual Crop | 15 | 2 | 0.13 | 121.14 | 8.08 | 13 |
| All | Visual Full | 20 | 4 | 0.20 | 216.15 | 10.81 | 16 |
| All | Visual Crop | 20 | 2 | 0.10 | 155.03 | 7.75 | 18 |

- Holdout: đã review đủ 15/15 Visual Full và 15/15 Visual Crop, đáp ứng phạm vi tối thiểu được giao. Visual Crop có thời gian review trung bình 8.08 giây so với 11.48 giây của Visual Full (giảm khoảng 29.64% theo số liệu chưa làm tròn). Trên toàn bộ 20 ảnh mỗi cấu hình, mức giảm khoảng 28.28%. Phạm vi crop nhỏ hơn full ở nhóm focus-region, nên không suy luận đây là lợi thế tốc độ sửa nội tại trên cùng khối lượng công việc.
- Cần đối chiếu lại `13_low-light` / `visual-crop` (dev): CSV ghi 0 thao tác, trong khi phép khớp tên chính xác phát hiện “Cháo thịt băm” thay cho “Cháo thịt bằm”. Chưa có ghi chú giải thích; có thể là cách gọi tương đương hoặc bỏ sót khi review, chưa xác nhận. Giữ nguyên CSV, thời gian đo và ground truth. Không dùng chênh lệch này để thay đổi quyết định trước holdout. Công cụ xuất số thao tác và thời gian, không lưu bản menu đã sửa để xác minh độc lập từng thao tác.
- Dataset synthetic nhỏ, chỉ giá đơn VND, chưa đại diện ảnh menu thực tế hoặc đa biến thể. Chưa kiểm thử fallback liên cấu hình, chưa đo thời gian sửa trên UI sản phẩm, chưa có đánh giá chi phí. Offline và live khác phiên bản Tesseract và môi trường. Chưa có dữ liệu manual review Text Pipeline nên không so sánh thời gian sửa giữa Visual và Text.
- Bổ sung bản tiếng Việt `DEV_DECISION.md` ghi nhận đề xuất trước holdout, không thay số liệu hoặc chính sách. Việc chạy holdout không thay thế chữ ký xác nhận chính thức của người phụ trách/reviewer. Reviewer Nguyễn Thiên Vũ chưa xác nhận. Cần thống nhất mặc định UI/API với nhóm nếu còn khác nhau; báo cáo này không thay đổi code sản phẩm.

## 8. Kết luận

Giữ chính sách đã chọn trên dev: Visual Full cho toàn ảnh, Visual Crop cho vùng người dùng chọn; Text Pipeline tương ứng làm dự phòng có cảnh báo và xác minh người dùng. Holdout ủng hộ chính sách Visual-first: 30/30 lượt Visual thành công, F1 common target 96.30–97.53%, trong khi Text Pipeline có 4 lỗi ở ảnh nghiêng. Visual Crop nhanh hơn Visual Full trung bình khoảng 2.85 giây trên holdout, nhưng không thay thế toàn ảnh khi người dùng cần toàn menu. Không tuyên bố fallback tự động đã hoạt động: benchmark không thử luồng đó. Kết luận benchmark tự động có thể báo cáo; manual review đã có đủ 40 lượt Visual với thời gian đo, còn một sai lệch dev cần làm rõ và reviewer xác nhận.

## 9. Minh chứng và bàn giao

`docs/evaluation/final-03-menu-ocr/live-faculty-ai/`: manifest.json, summary.json, 80 JSON trong runs/, manual_review.csv (40 lượt đo) và DEV_DECISION.md. Summary được tính lại từ cùng 80 lượt và CSV, chỉ thay các trường manual review; metric OCR gốc không đổi, không gọi API lại. Đối chiếu dataset/benchmark hash và 20 ảnh đã khớp; kiểm tra chuỗi key được cung cấp không xuất hiện trong ZIP, không thay thế rà soát bảo mật trước commit. Không commit `.env`, token hay thông tin nhạy cảm. Giữ nguyên baseline offline.
