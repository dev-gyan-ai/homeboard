# Multi-stage frontend image. Build context: ./frontend
FROM public.ecr.aws/docker/library/node:22.24.0-bookworm-slim AS base
WORKDIR /srv/frontend
RUN chown node:node /srv/frontend

FROM base AS deps
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci \
    && sha256sum package-lock.json | cut -d' ' -f1 > node_modules/.lock-sha

# Local development. The web-node-modules named volume shadows ./frontend/node_modules;
# the entrypoint re-installs when package-lock.json changed since the volume was filled.
FROM deps AS dev
COPY --chown=node:node docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
ENTRYPOINT ["sh", "/usr/local/bin/docker-entrypoint.sh"]
CMD ["npm", "run", "dev"]

# CI parity build; Vercel builds on its own.
FROM deps AS build
COPY --chown=node:node . .
RUN npm run build
