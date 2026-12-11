# Báo cáo Giai đoạn 3: Chuẩn hóa restaurant, hours và tags

- Generated at: `2026-12-10T06:54:07Z`
- Restaurants: **20**
- Quận 1: **10**
- Quận 5: **10**
- Có giờ mở cửa parse được: **11/20**
- Có phone chuẩn hóa: **10/20**
- Có ward từ nguồn: **0/20**
- Tổng tags: **61**
- Rating, review count và price level: **giữ null**, không suy đoán.

## Quy tắc

- Mỗi quán có đúng 7 trạng thái giờ theo weekday 0–6; ngày thiếu giữ `unknown`.
- Chuỗi giờ chỉ được parse khi khớp chắc chắn với cú pháp đang hỗ trợ.
- Tag chỉ dùng các giá trị phục vụ use case tìm món/recommendation và luôn có source/confidence.
- Website thứ hai được giữ trong `source_evidence.json` vì schema restaurant chỉ có một `source_url`.
- Chưa có bản ghi `verified`; việc xác minh cuối cùng vẫn cần Nghiệp review.

## Giờ chưa parse được

- Không có.
