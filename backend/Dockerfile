FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1

WORKDIR /app

# Cài Tesseract và dữ liệu ngôn ngữ Anh/Việt.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-vie \
    && rm -rf /var/lib/apt/lists/*

# Cài Python dependencies trước để tận dụng Docker build cache.
COPY pyproject.toml README.md ./
COPY app ./app

RUN python -m pip install --upgrade pip \
    && python -m pip install ".[dev]"

# Giữ test và fixture cần cho development/kiểm thử.
COPY tests ./tests
COPY evaluation ./evaluation
COPY data/datasets ./data/datasets

# Tạo các thư mục ghi dữ liệu khi chưa gắn volume.
RUN mkdir -p \
    /app/data/menu_uploads \
    /app/data/processed/menus/ocr_runs

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
