# Hook runner image: pre-commit + uv + Node + gitleaks. Developer tooling only.
FROM ghcr.io/astral-sh/uv:0.13.14 AS uv
FROM ghcr.io/gitleaks/gitleaks:v8.30.1 AS gitleaks
FROM public.ecr.aws/docker/library/node:22.24.0-bookworm-slim AS node

FROM public.ecr.aws/docker/library/python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /uvx /usr/local/bin/
COPY --from=gitleaks /usr/bin/gitleaks /usr/local/bin/gitleaks
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

ENV UV_TOOL_BIN_DIR=/usr/local/bin UV_TOOL_DIR=/opt/uv-tools
RUN uv tool install pre-commit==4.7.0

RUN git config --system --add safe.directory '*' \
    && mkdir -m 1777 /cache /repo /repo/frontend /repo/frontend/node_modules \
    && chmod 1777 /repo

ENV HOME=/cache/home \
    PRE_COMMIT_HOME=/cache/pre-commit \
    UV_CACHE_DIR=/cache/uv \
    UV_PROJECT_ENVIRONMENT=/cache/backend-venv \
    npm_config_cache=/cache/npm

WORKDIR /repo
