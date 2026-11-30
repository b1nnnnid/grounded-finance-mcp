# 1단계: 웹 화면 빌드
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2단계: API 서버 (FastAPI가 빌드한 화면까지 함께 서빙)
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8000 GFM_CACHE_DIR=/app/data/cache
COPY pyproject.toml README.md ./
COPY src ./src
COPY data ./data
COPY tests/fixtures ./tests/fixtures
RUN pip install --no-cache-dir -e .
COPY --from=web /web/dist ./web/dist
EXPOSE 8000
CMD ["grounded-finance-web"]
