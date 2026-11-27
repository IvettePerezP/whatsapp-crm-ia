FROM node:20-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund
COPY index.js .
ENV AUTH_DIR=/app/sesion
VOLUME ["/app/sesion"]
CMD ["node", "index.js"]
