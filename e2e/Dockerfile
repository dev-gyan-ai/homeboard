# Playwright end-to-end runner (S0-010). Build context: ./e2e
# The image tag and "@playwright/test" in package.json MUST be the same version: the browsers
# ship in the image, and a mismatched npm package cannot find them.
FROM mcr.microsoft.com/playwright:v1.66.0-noble

ENV npm_config_cache=/tmp/.npm \
    npm_config_update_notifier=false

# uid 1000 is the image's `ubuntu` user and the compose default HOST_UID.
RUN mkdir -p /e2e/node_modules && chown -R 1000:1000 /e2e
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
WORKDIR /e2e
USER 1000:1000

# The e2e-node-modules named volume shadows ./e2e/node_modules; it is filled from this layer
# the first time, and the entrypoint re-installs when package-lock.json changes later.
COPY --chown=1000:1000 package.json package-lock.json ./
RUN npm ci \
    && sha256sum package-lock.json | cut -d' ' -f1 > node_modules/.lock-sha

ENTRYPOINT ["sh", "/usr/local/bin/docker-entrypoint.sh"]
