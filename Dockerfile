# One container for Aiven Runtime: builds the React app, then FastAPI serves it and the API on port 8000.
# Connect the Aiven PostgreSQL service to the app with DATABASE_URL as its variable (docs/DEPLOY.md).
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.10.11 /uv /usr/local/bin/uv
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/backend/.venv/bin:$PATH" RESEARCH_MODE=live
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/launchday ./launchday
COPY --from=frontend /app/frontend/dist /app/frontend/dist
EXPOSE 8000
# One process: runs, chat locks and the scheduler live in memory. Tables are created at startup.
CMD ["uvicorn", "launchday.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
