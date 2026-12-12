# Routes

Tính năng tính toán và hiển thị tuyến đường từ điểm xuất phát (`origin`) tới quán ăn (`destination`) trên bản đồ Leaflet. Khi có tuyến đường khả dụng từ backend (`/api/v1/routes/compute`), module vẽ `L.polyline` và thu phóng (`fitBounds`) theo lộ trình; khi tuyến đường không khả dụng hoặc lỗi, module xóa polyline cũ và trả về khoảng cách ước tính đường chim bay (Haversine) dạng chữ để không làm gián đoạn kết quả quán.

## Cấu trúc thư mục

* `algorithm.js`: Chứa các hàm thuần để chuẩn hóa dữ liệu phản hồi từ API (`normalizeRouteResponse`), định dạng quãng đường/thời gian (`formatDistanceLabel`, `formatDurationLabel`), và xây dựng trạng thái hiển thị (`buildRouteDisplayState`) gồm chế độ `polyline` hoặc fallback `haversine_text`.
* `api.js`: Gửi request `POST /api/v1/routes/compute` thông qua `core/api-client.js`, kiểm tra tính hợp lệ của tọa độ đầu vào bằng `core/geo.js` và hỗ trợ hủy request thông qua `AbortSignal`.
* `view.js`: Điều khiển layer vẽ tuyến đường (`L.layerGroup` + `L.polyline`) trên instance bản đồ Leaflet thông qua `createMapRouteController(map, options)`.
* `index.js`: Điểm xuất (export) công khai các hàm xử lý dữ liệu, gọi API và bộ điều khiển vẽ tuyến đường trên bản đồ.

## Public API

* `normalizeRouteResponse(payload)`: Chuẩn hóa trạng thái (`available`, `unavailable`, `error`), quãng đường, thời gian, phương thức di chuyển và mảng tọa độ `geometry` (`[lat, lng][]`).
* `buildRouteDisplayState(origin, destination, rawResponse)`: Trả về trạng thái hiển thị (`mode: 'polyline' | 'haversine_text' | 'invalid_destination'`), chuỗi mô tả quãng đường/thời gian hoặc khoảng cách ước tính dạng chữ.
* `requestComputedRoute(origin, destination, options)`: Gọi API tính tuyến đường với `travelMode` (mặc định `'DRIVE'`), `timeoutMs` và `signal`.
* `createMapRouteController(map, options)`: Trả về các phương thức `renderRoute(origin, destination, rawResponse, { fit })`, `clearRoute()` và `destroy()`.

## Quan hệ với Search Area & Styling

* Bản đồ Leaflet, marker quán và điểm xuất phát (GPS hoặc điểm do người dùng chọn) được quản lý tại `features/search-area`.
* Phần nút bấm và thông báo trạng thái hiện tận dụng các class và CSS token có sẵn của `features/search-area/style.css`; nếu cần tùy biến giao diện riêng cho tuyến đường, có thể bổ sung `style.css` ngay tại thư mục `features/routes/`.