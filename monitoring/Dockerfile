# Service « drift » (TICKET-76) : relance drift.py à intervalle régulier.
# Construit depuis la racine du repo (context: .. dans monitoring/docker-compose.yml).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

# Dépendances d'abord (couche mise en cache tant que uv.lock ne change pas)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY config.yaml ./
RUN uv sync --frozen --no-dev

CMD ["uv", "run", "--no-sync", "python", "-m", "phishing_detection.monitoring.drift", "--loop"]
