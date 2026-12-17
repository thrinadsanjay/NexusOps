# Build the SPA in CI / `docker compose build`. Runtime is nginx only —
# Vite/esbuild at container start fails on Proxmox LXC (ENOTCONN on spawn).
FROM node:20-bookworm-slim@sha256:2cf067cfed83d5ea958367df9f966191a942351a2df77d6f0193e162b5febfc0 AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --include=optional
COPY . .
# Leave empty so the image is host-agnostic; config.js + nginx /api proxy
# pick up VITE_API_BASE_URL / PUBLIC_HOST at container start.
ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npx vite build

FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint.d/99-nexusops-config.sh /docker-entrypoint.d/99-nexusops-config.sh
RUN chmod +x /docker-entrypoint.d/99-nexusops-config.sh
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 5173
