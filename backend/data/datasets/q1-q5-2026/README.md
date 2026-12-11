# Dataset Quận 1–Quận 5 (2026)

Dataset gồm 20 quán tại TP. Hồ Chí Minh: 10 quán Quận 1 và 10 quán Quận 5.

## Thành phần

- 20 restaurant records có tọa độ và URL nguồn OpenStreetMap;
- 20 active menus, 151 món và 193 biến thể giá;
- 16 menu đã đối chiếu ảnh, 4 menu còn `unverified` do chưa chắc đúng chi nhánh;
- 360 review evaluation fixtures, đúng 18 bản ghi/quán.

`reviews.json` không phải đánh giá khách hàng thật. Chỉ dùng để test/demo Review
Reliability và không dùng kết quả để đưa ra kết luận về quán.

## Seed và kiểm tra

Từ thư mục `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.data.seed_db --fixture-root data\datasets\q1-q5-2026 --reset
.\.venv\Scripts\python.exe data\collect_data\validate_seeded_dataset.py
.\.venv\Scripts\python.exe data\collect_data\smoke_test_final_dataset_api.py
```

Không commit `data/food_decision.db`; database phải được tái tạo từ JSON. Xem
`dataset_manifest.json` để biết checksum, provenance và giới hạn.
