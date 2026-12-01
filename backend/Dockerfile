# FastAPI backend for a single always-on container (Render, Railway, Fly.io...). The frontend is
# deployed separately on Vercel, which forwards /api/* here (frontend/vercel.json).
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.10.11 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY launchday ./launchday
# One process: runs, chat locks and the scheduler live in memory. --proxy-headers reads the client
# address from X-Forwarded-For (used by the sign-in rate limit) behind the host's proxy and Vercel.
CMD ["sh", "-c", "exec uvicorn launchday.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]
