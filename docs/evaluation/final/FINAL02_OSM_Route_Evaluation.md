# FINAL-02 — Báo cáo đánh giá OSM Route

## 1. Mục tiêu

Phần đánh giá của Lê Vĩnh Trọng kiểm tra khả năng tìm và hiển thị tuyến đường từ vị trí xuất phát đến một quán được chọn trên dataset Quận 1–Quận 5. Hệ thống dùng dữ liệu bản đồ OpenStreetMap qua OSRM, không phụ thuộc Google Routes API.

Các câu hỏi đánh giá chính:

- Dataset có đủ tọa độ hợp lệ để tính tuyến đường hay không?
- OSRM có trả về tuyến đường, khoảng cách, thời gian và hình học hợp lệ hay không?
- Độ trễ có phù hợp với một thao tác được gọi theo yêu cầu người dùng hay không?
- Khi provider không dùng được, hệ thống có giữ kết quả quán và chuyển sang khoảng cách Haversine hay không?

## 2. Thiết kế đánh giá

### 2.1. Dataset

Database được seed từ fixture Quận 1–Quận 5 và đã vượt qua kiểm tra ràng buộc:

| Thuộc tính | Kết quả |
|---|---:|
| Tổng số quán | 20 |
| Quán tại Quận 1 | 10 |
| Quán tại Quận 5 | 10 |
| Quán thiếu menu đang hoạt động | 0 |
| Tọa độ không hợp lệ | 0 |
| Lỗi khóa ngoại | 0 |

File `osm_final_cases.json` chứa 20 cặp origin–destination, vượt yêu cầu tối thiểu 10 cặp. Các trường hợp gồm:

- 5 tuyến từ điểm Quận 1 đến quán Quận 1;
- 5 tuyến từ điểm Quận 5 đến quán Quận 5;
- 5 tuyến từ điểm Quận 1 đến quán Quận 5;
- 5 tuyến từ điểm Quận 5 đến quán Quận 1.

### 2.2. Quy trình

1. Gửi từng cặp tọa độ đến endpoint `POST /api/v1/routes/compute` với chế độ `DRIVE`.
2. Backend gọi OSRM public demo endpoint và giải mã polyline.
3. Mỗi lượt chạy lưu HTTP status, provider, route status, latency, distance, duration, geometry và lỗi.
4. Kiểm tra kết quả thực tế có khớp trạng thái mong đợi hay không.
5. Tính success rate, tỷ lệ có distance/duration, geometry validity, mean/P95 latency và fallback coverage.

Một pilot case được chạy trước khi chạy đủ 20 trường hợp. Kết quả pilot thành công và không được tính thay cho final benchmark.

## 3. Kết quả final benchmark

| Metric | Kết quả |
|---|---:|
| Số lượt chạy | 20 |
| Route status `available` | 20/20 |
| Route success rate | **100%** |
| Có khoảng cách | **100%** |
| Có thời gian | **100%** |
| Geometry hợp lệ về cấu trúc | **100%** |
| Khớp expected status/provider | **20/20** |
| Lỗi/timeout/no-route | 0 |
| Mean latency | **771.18 ms** |
| P95 latency | **865.97 ms** |
| Latency nhỏ nhất–lớn nhất | 643.22–1,062.27 ms |

Các tuyến có khoảng cách từ **550 m đến 5,243 m**, trung bình **2,441.05 m**. Thời gian OSRM trả về từ **59 đến 445 giây**, trung bình **227.85 giây**.

Kết quả cho thấy OSRM đáp ứng ổn định trên 20 tọa độ Quận 1–Quận 5 trong thời điểm benchmark. Độ trễ dưới khoảng 1.1 giây phù hợp với cách hệ thống chỉ gọi route khi người dùng yêu cầu chỉ đường cho một quán.

## 4. Kiểm tra tích hợp hệ thống

### 4.1. Backend

- Provider có thể bật/tắt bằng `ENABLE_OSRM_ROUTES`.
- URL và timeout được cấu hình bằng `OSRM_API_URL` và `ROUTES_TIMEOUT_SECONDS`.
- Backend phân biệt `available`, `unavailable` và `error`.
- Dữ liệu khoảng cách, thời gian và encoded polyline được kiểm tra trước khi trả về.
- `NoRoute` hoặc `NoSegment` trả về `unavailable`; lỗi mạng, dữ liệu sai hoặc timeout trả về `error`.

Ngày 14/12/2026, 16 test backend liên quan route và endpoint đều pass.

### 4.2. Frontend

Route không được gọi hàng loạt trong lúc tìm kiếm hoặc xếp hạng. Lời gọi chỉ xảy ra sau khi người dùng chọn nút **Chỉ đường** của một quán. Frontend sau đó:

1. lấy GPS, điểm xuất phát đã chọn hoặc tâm tìm kiếm;
2. gọi `/api/v1/routes/compute` cho đúng quán đang chọn;
3. kiểm tra distance, duration và geometry;
4. vẽ polyline và hiển thị số kilomet, số phút;
5. nếu provider lỗi hoặc dữ liệu không hợp lệ, giữ quán và hiển thị khoảng cách Haversine dạng thông báo.

Ngày 14/12/2026, 9 test frontend mục tiêu đều pass, bao gồm request API, validation tọa độ, trạng thái unavailable/error, chuẩn hóa geometry và Haversine fallback.

## 5. Phân tích fallback

Final benchmark không gặp lỗi provider: cả 20 lượt đều `available`. Vì vậy:

- **không thể tính fallback rate thực nghiệm** từ bộ chạy live;
- `fallback observation coverage = 0/20`, không được diễn giải thành fallback rate bằng 0%;
- unit test chứng minh logic xử lý `unavailable` và `error`, nhưng chưa thay thế được bằng chứng end-to-end khi OSRM thật bị timeout hoặc ngừng hoạt động.

Để hoàn tất bằng chứng fallback, cần chạy ít nhất một ca có kiểm soát bằng cách dùng URL OSRM không khả dụng hoặc timeout rất ngắn, sau đó chụp UI chứng minh quán vẫn tồn tại và khoảng cách Haversine được hiển thị.

## 6. Giới hạn

- OSRM public endpoint chỉ phù hợp proof of concept, không có cam kết SLA cho production.
- Geometry validity hiện chỉ kiểm tra cấu trúc polyline; chưa chứng minh từng tuyến khớp hoàn toàn với đường thực tế.
- Chưa có checklist hoặc screenshot xác nhận trực quan pin, địa chỉ và polyline của từng trường hợp trên Leaflet.
- Benchmark chỉ đại diện cho 20 tuyến trong Quận 1 và Quận 5 tại một thời điểm.
- Thời gian OSRM là ước tính tuyến đường, không phản ánh giao thông thời gian thực.

## 7. Kết luận

Phần route đã đạt yêu cầu kỹ thuật chính của proof of concept: dùng OSRM/OpenStreetMap, gọi theo yêu cầu cho một quán, trả đủ distance/duration/geometry và chạy thành công 20/20 trường hợp với độ trễ trung bình dưới một giây.

Tuy nhiên, task route chỉ nên được xem là **hoàn thành có điều kiện**. Happy path đã có evidence đầy đủ; bằng chứng fallback live và kiểm tra trực quan độ đúng của tuyến đường vẫn cần bổ sung trước khi kết luận hoàn thành toàn bộ deliverable của Vĩnh Trọng.

## 8. Evidence

- Test cases: `docs/evaluation/final-02-osm-route/osm_final_cases.json`
- Raw final runs: `docs/evaluation/final-02-osm-route/final_v040/raw_results.json`
- Final metrics: `docs/evaluation/final-02-osm-route/final_v040/summary.json`
- Dataset validation: `docs/evaluation/final-02-osm-route/dataset_final_validation.json`
- Pilot run: `docs/evaluation/final-02-osm-route/pilot_v040/`
- Evaluation runner: `backend/evaluation/osm_route_runner.py`
- Metrics calculator: `backend/evaluation/osm_route_metrics.py`
- Backend provider: `backend/app/features/routes/provider.py`
- Frontend integration: `frontend/src/app.js` và `frontend/src/features/search-area/`

