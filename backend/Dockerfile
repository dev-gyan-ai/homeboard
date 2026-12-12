# Multi-stage backend image. Build context: ./backend
FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /uvx /bin/
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH
RUN useradd --uid 1000 --create-home app \
    && mkdir /opt/venv /srv/backend \
    && chown app:app /opt/venv /srv/backend
WORKDIR /srv/backend

# Local development, CI and the cron runner. The venv lives in /opt/venv, outside the
# bind mount of ./backend; after a uv.lock change run `make build`.
FROM base AS dev
USER app
COPY --chown=app:app pyproject.toml uv.lock ./
RUN uv sync --frozen --no-cache --all-groups --no-install-project
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "app", "--no-access-log"]

# Portable container host (not used by Vercel).
FROM base AS prod
USER app
COPY --chown=app:app pyproject.toml uv.lock ./
RUN uv sync --frozen --no-cache --no-dev --group migrate --no-install-project
COPY --chown=app:app app ./app
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app alembic.ini ./
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*", "--no-access-log"]
