# Image de l'API : Python 3.12 + uv + les dépendances du projet + notre code.
FROM python:3.12-slim

# On récupère uv depuis son image officielle (même version que sur nos PC).
COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /uvx /bin/

WORKDIR /app

# 1) D'abord seulement les dépendances : Docker garde cette étape en cache
#    tant que pyproject.toml et uv.lock ne changent pas.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) Ensuite notre code et la config.
COPY src ./src
COPY config.yaml ./
RUN uv sync --frozen --no-dev

# Utiliser le Python de l'environnement créé par uv, et dire où est la config.
ENV PATH="/app/.venv/bin:$PATH" \
    CONFIG_PATH=/app/config.yaml
