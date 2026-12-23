# Backend: slim Python runtime, production-ish install from requirements.lock.txt.
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/app

# Install OS deps and Python requirements first for layer caching.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.lock.txt ./
RUN pip install -r requirements.lock.txt

# Application + migrations + seed.
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

EXPOSE 8000

# Launch migrates, seeds (idempotent) and serves.
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
