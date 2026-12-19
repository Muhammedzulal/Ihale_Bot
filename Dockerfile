# Production Dockerfile — İhale Bot (API + Modern Web + Dashboard + Scheduler + Telegram Bot)
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Europe/Istanbul

WORKDIR /app

# Sistem bağımlılıkları (tzdata, healthcheck için curl, taranmış PDF OCR için Tesseract + Türkçe dil paketi)
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl tzdata tesseract-ocr tesseract-ocr-tur \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install -r requirements.txt pytesseract

COPY ihalebot ./ihalebot
COPY api ./api
COPY web ./web
COPY dashboard ./dashboard
COPY config ./config
COPY data/ornek ./data/ornek
COPY reports ./reports

# Non-root kullanıcı ile güvenli çalıştırma
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/data /app/models /app/reports \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000 8501

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
