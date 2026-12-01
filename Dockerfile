# Dockerfile triển khai Backend Python FastAPI + PostgreSQL cho Render / Railway
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Cài đặt font DejaVu Unicode hỗ trợ xuất báo cáo PDF tiếng Việt (ReportLab)
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Cài đặt các thư viện Python của Server
COPY server/requirements.txt /app/server/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/server/requirements.txt

# Chỉ sao chép mã nguồn Server và tệp khởi chạy (không sao chép .env hay dữ liệu cục bộ)
COPY server/alembic.ini /app/server/alembic.ini
COPY server/alembic /app/server/alembic
COPY server/app /app/server/app
COPY server_launcher.py /app/server_launcher.py

RUN mkdir -p /app/server/data /app/server/backups

EXPOSE 8000

CMD ["python", "server_launcher.py"]
