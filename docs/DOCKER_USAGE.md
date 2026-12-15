# Chạy Food Decision System bằng Docker

## Điều kiện

- Docker Desktop đang ở trạng thái **Engine running**.
- Chạy lệnh tại thư mục gốc `food-decision-solution`.
- Giữ API key thật trong `backend/.env`; không commit file này.

## 1. Khởi động lần đầu

Chỉ tạo `.env` khi file chưa tồn tại, sau đó điền API key cần dùng:

```powershell
if (-not (Test-Path backend\.env)) {
  Copy-Item backend\.env.example backend\.env
}
```

Build image:

```powershell
docker compose build
```

`docker compose build` chỉ tạo image; lệnh này không khởi động hoặc thay container đang chạy.

Tạo database Quận 1–Quận 5 lần đầu:

```powershell
docker compose run --rm backend `
  python -m app.data.seed_db `
  --fixture-root data/datasets/q1-q5-2026 `
  --reset
```

> `--reset` tạo lại `backend/data/food_decision.db`. Không chạy lại lệnh này nếu muốn giữ dữ liệu runtime hiện tại.

Khởi động hệ thống:

```powershell
docker compose up -d
docker compose ps
```

- Frontend: <http://127.0.0.1:5173/#/>
- Backend Swagger: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/v1/health>

## 2. Sử dụng hằng ngày

```powershell
# Khởi động
docker compose up -d

# Xem trạng thái
docker compose ps

# Xem log
docker compose logs -f

# Build lại sau khi thay đổi code hoặc dependency
docker compose up --build -d
```

Nhấn `Ctrl+C` để thoát chế độ xem log; container vẫn tiếp tục chạy.

## 3. Chạy test

```powershell
docker compose run --rm --no-deps `
  -e FOOD_DECISION_DB_PATH=/tmp/food_decision_test.db `
  backend python -m pytest --basetemp /tmp/pytest
docker compose run --rm frontend npm test
docker compose run --rm frontend npm run build
```

## 4. Kết thúc

```powershell
docker compose down
```

Lệnh trên dừng container nhưng giữ database, ảnh menu và kết quả OCR trong `backend/data`.

Không dùng `docker compose down -v` trong quy trình thông thường.
