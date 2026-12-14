FROM node:22-alpine AS build
WORKDIR /src
ENV npm_config_registry=https://registry.npmmirror.com
COPY 源码/jshERP-web/package*.json ./
RUN --mount=type=cache,target=/root/.npm npm install --legacy-peer-deps --no-audit --no-fund
COPY 源码/jshERP-web/ ./
RUN NODE_OPTIONS=--max-old-space-size=3072 npm run build

FROM caddy:2.11.4-alpine
COPY 构建/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/dist /srv
