# Feature: Routes (OSRM Proof of Concept)

Tính tuyến đường lái xe từ điểm xuất phát (`origin`) đến một quán ăn được chọn (`destination`) bằng **OSRM** trên dữ liệu OpenStreetMap, không phụ thuộc Google Routes API hay Google API key.

## 1. Endpoint

- **Method & Path:** `POST /api/v1/routes/compute`

### Request Body (`camelCase`, hỗ trợ nhận cả `snake_case`)

```json
{
  "origin": { "lat": 10.762622, "lng": 106.660172 },
  "destination": { "lat": 10.776889, "lng": 106.700806 },
  "travelMode": "DRIVE"
}