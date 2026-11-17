# syntax=docker/dockerfile:1
# Pin the base image by digest before production (Phase 9).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Unprivileged runtime user.
RUN groupadd --system app && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app

COPY requirements.txt ./
RUN pip install -r requirements.txt

# --- dev: adds test/lint tools; source is bind-mounted by docker-compose -------------
FROM base AS dev
COPY requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY --chown=app:app . .
RUN pip install --no-deps -e .
USER app
EXPOSE 5000
CMD ["flask", "--app", "wsgi", "run", "--host", "0.0.0.0", "--port", "5000", "--debug"]

# --- prod: application code only -----------------------------------------------------
FROM base AS prod
COPY --chown=app:app . .
USER app
EXPOSE 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "3", "--access-logfile", "-", "wsgi:app"]
