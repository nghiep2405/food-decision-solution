# FINAL-03 — Menu OCR verification benchmark

- **Owner:** Lê Đặng Nhựt Anh (`25127264`)
- **Dataset:** `final03_synthetic_v1`, 20 ảnh synthetic thuộc 5 nhóm: clear, multi-column, rotated, low-light và focus-region.
- **Split:** 5 ảnh dev, 15 ảnh holdout test.
- **Ground-truth review:** checklist ghi nhận đã kiểm tra 20/20 ảnh, 120 món full và 108 món trong crop vào ngày 28/11/2026.
- **Evidence thực sự đã có:** 40 lượt Tesseract stage, gồm 20 full và 20 crop.
- **Evidence chưa có:** benchmark end-to-end Visual AI/Text Pipeline cho 4 cấu hình và thời gian sửa tay.

## 1. Tình trạng artifact hiện tại

| Hạng mục | Trạng thái |
|---|---|
| 20 ảnh và checklist kiểm tra nhãn | Có |
| Tesseract `vie+eng` full/crop | Đã chạy 40 lượt |
| Visual AI full/crop | Chưa chạy benchmark chính thức |
| Text Pipeline end-to-end full/crop | Chưa chạy benchmark chính thức |
| Dish precision/recall/F1 trên normalized JSON | Chưa có |
| Exact-price accuracy theo từng món | Chưa có |
| Valid-JSON/success rate của Faculty AI | Chưa có |
| Manual correction count/time | Chưa có |
| Default/fallback dựa trên benchmark | Chưa quyết định |

`ground_truth_final.json` hiện không parse được vì thiếu dấu phẩy sau `annotation_status`; chạy `test_benchmark.py` cho kết quả **3 failed, 1 passed**. SHA256 dataset hiện tại cũng khác `dataset_sha256` trong Tesseract manifest. Vì vậy cần sửa và review lại artifact nguồn trước khi chạy benchmark cuối, nhưng không được điều chỉnh nhãn dựa trên output OCR.

## 2. Tesseract stage — common target

Các số dưới đây chỉ đo tên món xuất hiện và token giá xuất hiện trong raw text. Chúng **không phải** dish F1, không chứng minh tên–giá được ghép đúng và không bao gồm Faculty AI/normalizer.

| Split | Mode | Runs | Name presence recall | Price token recall | Mean latency | Empty text |
|---|---|---:|---:|---:|---:|---:|
| All | Full | 20 | 79.63% (86/108) | 77.78% (84/108) | 320.97 ms | 2 |
| All | Crop | 20 | 79.63% (86/108) | 87.96% (95/108) | 319.57 ms | 2 |
| Dev | Full | 5 | 85.19% (23/27) | 77.78% (21/27) | 341.68 ms | 0 |
| Dev | Crop | 5 | 88.89% (24/27) | 96.30% (26/27) | 348.80 ms | 0 |
| Holdout test | Full | 15 | 77.78% (63/81) | 77.78% (63/81) | 314.06 ms | 2 |
| Holdout test | Crop | 15 | 76.54% (62/81) | 85.19% (69/81) | 309.83 ms | 2 |

Trên holdout, crop tăng price-token recall từ 77.78% lên 85.19%, nhưng name-presence recall giảm nhẹ từ 77.78% xuống 76.54%. Latency gần như tương đương, nên chưa có bằng chứng crop làm pipeline tổng nhanh hơn.

## 3. Phân tích theo nhóm ảnh

| Group | Full name | Crop name | Full price | Crop price | Nhận xét |
|---|---:|---:|---:|---:|---|
| Clear | 100.00% | 83.33% | 100.00% | 100.00% | Crop có thể làm mất tên dù giá vẫn xuất hiện. |
| Multi-column | 100.00% | 100.00% | 100.00% | 100.00% | Token đầy đủ nhưng chưa chứng minh đúng thứ tự tên–giá. |
| Low-light | 100.00% | 100.00% | 100.00% | 100.00% | Tốt trên ảnh synthetic hiện tại. |
| Focus-region | 100.00% | 91.67% | 100.00% | 100.00% | Crop giảm nội dung ngoài vùng nhưng bỏ một tên. |
| Rotated | 8.33% | 29.17% | 0.00% | 45.83% | Điểm yếu chính; hai ảnh trả raw text rỗng ở cả hai mode. |

## 4. Kết luận có thể sử dụng

- Crop có tín hiệu cải thiện khả năng đọc token giá, đặc biệt với focus region và một số ảnh rotated.
- Crop không luôn tốt hơn: name recall trên holdout giảm nhẹ và clear/focus-region có trường hợp mất tên.
- Rotated menus là failure mode lớn nhất; cần deskew/orientation correction hoặc dựa nhiều hơn vào Visual AI.
- Chưa thể chọn Visual AI hay Text Pipeline làm default vì chưa có 80 lượt benchmark end-to-end dự kiến (`20 ảnh × 4 cấu hình`).
- UI hiện chọn Visual AI mặc định, trong khi backend form default là `text_pipeline`; đây là hành vi chưa đồng nhất, không phải kết luận từ benchmark.

## 5. Artifact và cách hoàn tất

- [Raw Tesseract stage results](TESSERACT_STAGE_RESULTS.json)
- [Preliminary Tesseract report](TESSERACT_PRELIMINARY_REPORT.md)
- Source dataset/checklist/script: `backend/app/features/menu/evaluation/`

Sau khi sửa JSON và xác nhận SHA/evidence, chạy từ `backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest app/features/menu/evaluation/test_benchmark.py -q
.\.venv\Scripts\python.exe -m app.features.menu.evaluation.benchmark run --limit 1 --output <output-folder>
.\.venv\Scripts\python.exe -m app.features.menu.evaluation.benchmark run --output <output-folder>
```

Chỉ chạy full benchmark sau khi smoke test thành công và có quota Faculty AI. Báo cáo cuối phải có dish F1, exact-price accuracy, valid-JSON/success rate, latency, correction time và giới hạn của dữ liệu synthetic.
