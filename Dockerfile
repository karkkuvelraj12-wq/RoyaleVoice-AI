# Hosted Simulator Dashboard (Cloud Run compatible).
# Note: Local microphone capture (M1) and ADB device perception (M2) run locally on the user's host,
# never inside a remote cloud container.
FROM node:22-alpine

WORKDIR /app

COPY package.json server.cjs index.html styles.css app.js ./
COPY frontend ./frontend
COPY shared/catalog.json ./shared/catalog.json

ENV HOST=0.0.0.0
ENV PORT=8080

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD wget -qO- http://127.0.0.1:${PORT}/healthz || exit 1

USER node

CMD ["node", "server.cjs"]
