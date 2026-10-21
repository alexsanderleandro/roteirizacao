# syntax=docker/dockerfile:1
# Imagem da API Central. Construida no CI e pelo Render a partir de api/.

# ---------- build: resolve as dependencias exatamente como no uv.lock ----------
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencias primeiro, codigo depois: mudar so o codigo reaproveita a camada pesada.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# ---------- runtime: so o virtualenv, sem uv nem codigo-fonte solto ----------
FROM python:3.13-slim
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
# Migracoes rodam pelo GitHub Actions; ficam na imagem para emergencia (shell no container).
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app alembic ./alembic

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8000
USER app
EXPOSE 8000

# --proxy-headers: atras do proxy do Render, o IP do cliente chega em
# X-Forwarded-For. Sem isso o rate limit de /auth/* contaria todos como um so IP.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --proxy-headers --forwarded-allow-ips='*'"]
