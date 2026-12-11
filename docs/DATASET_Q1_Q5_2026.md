# Hướng dẫn dataset Quận 1 và Quận 5

## 1. Phạm vi và độ đầy đủ

| Thành phần | Kết quả | Trạng thái |
|---|---:|---|
| Quán Quận 1 | 10 | Đủ phạm vi |
| Quán Quận 5 | 10 | Đủ phạm vi |
| Active menu | 20/20 | Đủ |
| Menu đã đối chiếu ảnh | 16/20 | 4 menu còn `unverified` |
| Món / biến thể | 151 / 193 | Mọi món có giá hoặc khoảng giá |
| Review evaluation | 360 | 18/quán; không phải review thật |
| Giờ mở cửa | 140 records | Dùng `unknown` khi thiếu nguồn |
| Rating và review count thật | 0/20 | Giữ `null`, không suy đoán |

Nguồn địa điểm là OpenStreetMap và phải giữ attribution:
`© OpenStreetMap contributors` — <https://www.openstreetmap.org/copyright>.
Menu được tạo bằng Faculty AI Visual OCR (`Qwen-27B`) rồi áp dụng override sau
đối chiếu ảnh. Review chỉ là `synthetic_evaluation_fixture` phục vụ thuật toán.

## 2. Cấu trúc và cách seed

```text
backend/data/datasets/q1-q5-2026/
├── raw/restaurant-sources/restaurants.json
├── raw/reviews/reviews.json
├── processed/menus/normalized_menus.json
└── dataset_manifest.json
```

Từ thư mục `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.data.seed_db --fixture-root data\datasets\q1-q5-2026 --reset
```

Lệnh tạo lại `data/food_decision.db`. Database bị Git ignore; JSON và manifest
mới là nguồn tái tạo. Muốn dùng fixture development cũ, bỏ `--fixture-root`.

## 3. Kiểm tra lại dataset

```powershell
.\.venv\Scripts\python.exe data\collect_data\package_runtime_dataset.py
.\.venv\Scripts\python.exe -m app.data.seed_db --fixture-root data\datasets\q1-q5-2026 --reset
.\.venv\Scripts\python.exe data\collect_data\validate_seeded_dataset.py
.\.venv\Scripts\python.exe data\collect_data\smoke_test_final_dataset_api.py
.\.venv\Scripts\python.exe -m pytest --basetemp ".tmp\pytest-final-data"
```

Các kiểm tra không cần API key và không gọi dịch vụ ngoài. Review explanation
dùng fake provider; recommendation chủ động kiểm tra deterministic fallback khi
thiếu Faculty AI credentials.

## 4. Evidence kỹ thuật ngày 11/12/2026

- Seed lần đầu và lần hai đều cho 20 restaurants, 20 menus và 360 reviews.
- SQLite có 151 menu items, 193 variants, 61 tags và 140 hour records.
- Quận 1/Quận 5 lần lượt có 10 quán active; mọi quán có đúng một active menu.
- Không có lỗi foreign key, external ID trùng, tọa độ sai hoặc giá không hợp lệ.
- Direct search `bánh mì` trả Bánh Mì Huỳnh Hoa và budget summary hoàn chỉnh.
- Recommendation tại Quận 5 trả 17 candidates; top của smoke case là Baoz Dimsum.
- Review Reliability tạo cả `textSimilarity` và `metadataAnomaly`, evidence đủ.
- 13 data-pipeline tests và toàn bộ 156 backend tests đều pass.

Evidence máy đọc:

- `backend/data/collect_data/processed/stage_7_database_validation.json`;
- `backend/data/collect_data/processed/stage_7_api_smoke.json`;
- `backend/data/datasets/q1-q5-2026/dataset_manifest.json`.

## 5. Giới hạn và quy tắc trình bày

1. 20 quán không đại diện thống kê cho toàn bộ Quận 1 và Quận 5.
2. Rating và review count thật chưa có nguồn được phép nên vẫn là `null`.
3. Review fixtures không phải ý kiến khách hàng và không được dùng để kết luận
   quán có seeding, spam hoặc hành vi sai phạm.
4. Bốn menu chưa chắc đúng chi nhánh: Cơm Gà Tam Kỳ Hồng Nga, Phố Nhật Quán,
   Cơm Gà Đông Nguyên và Dim Tu Tac.
5. Giá và món có thể thay đổi; `verified` chỉ xác nhận chép đúng ảnh, không xác
   nhận quán vẫn bán ở thời điểm hiện tại.
6. Ảnh menu hiện chỉ dùng làm tài liệu tham khảo học thuật theo manifest.
7. Smoke test xác nhận contract, router, service và repository offline. Khi demo
   bằng agent thật, cần cấu hình key riêng và xác nhận lại kết quả nghiệp vụ.

## 6. Khi cập nhật dữ liệu

- Không sửa raw OCR response hoặc ảnh gốc; ghi override và version mới.
- Chạy lại package, seed, validation, smoke test và pytest theo đúng thứ tự.
- Không nâng `unverified` thành `verified` nếu chưa đối chiếu đúng chi nhánh.
- Không trộn review thật với evaluation fixture; dùng dataset/provenance riêng.
