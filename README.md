# Food Decision System

Hệ thống hỗ trợ tìm quán theo vị trí, đọc menu bằng OCR, ước tính ngân sách, phân tích tín hiệu review và xếp hạng gợi ý.

## Chạy bằng Docker

Hướng dẫn đầy đủ: [docs/DOCKER_USAGE.md](docs/DOCKER_USAGE.md).

```powershell
# Khởi động
docker compose up -d

# Mở frontend
Start-Process http://127.0.0.1:5173/#/

# Kết thúc an toàn và giữ dữ liệu
docker compose down
```

Lần chạy đầu cần build image, cấu hình `backend/.env` và seed database theo tài liệu hướng dẫn.

## Chạy trực tiếp không dùng Docker

- Backend: [backend/README.md](backend/README.md)
- Frontend: [frontend/README.md](frontend/README.md)
