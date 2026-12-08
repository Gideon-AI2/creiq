FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app/backend

# libexpat1: runtime dependency of the osmium wheel.
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml ./
RUN mkdir creiq && touch creiq/__init__.py && pip install -e ".[dev]"

COPY backend/ ./
COPY data/registry /app/data/registry
COPY data/underwriting /app/data/underwriting

RUN useradd --create-home creiq && mkdir -p /app/data/cache && chown -R creiq /app
USER creiq

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn creiq.api.main:app --host 0.0.0.0 --port 8000"]
