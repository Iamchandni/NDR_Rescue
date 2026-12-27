FROM node:22-alpine AS web-build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY backend ./backend
RUN pip install --no-cache-dir .
COPY --from=web-build /web/dist ./web/dist
ENV PYTHONPATH=/app/backend
ENV DATABASE_URL=sqlite:////app/runtime/ndr_rescue.db
EXPOSE 8000
CMD ["sh", "-c", "uvicorn ndr_rescue.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
