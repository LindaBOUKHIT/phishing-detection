"""Connexion PostgreSQL et tables utilisées par le monitoring (contrat C6)."""

from __future__ import annotations

import os

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Engine,
    Float,
    Integer,
    MetaData,
    Table,
    Text,
    create_engine,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from phishing_detection.data import _load_dotenv_values

metadata = MetaData()

# Table écrite par le monitoring (TICKET-66), lue par Grafana.
drift_table = Table(
    "drift",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("feature", Text, nullable=False),  # nom de la feature, ou 'dataset'
    Column("drift_score", Float, nullable=False),
    Column("is_drifted", Boolean, nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Table remplie par l'API (TICKET-47). Déclarée ici seulement pour les tests et la
# simulation : c'est l'API qui la crée en production.
predictions_table = Table(
    "predictions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("url", Text, nullable=False),
    Column("features", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("label", Text, nullable=False),
    Column("proba_phishing", Float, nullable=False),
    Column("model_version", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)


def database_url() -> str:
    """URL SQLAlchemy construite à partir des variables POSTGRES_* (voir .env.example)."""
    _load_dotenv_values()  # même lecture du .env que pour S3 (TICKET-40)
    if url := os.getenv("DATABASE_URL"):
        return url
    user = os.getenv("POSTGRES_USER", "phishing")
    password = os.getenv("POSTGRES_PASSWORD", "")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    name = os.getenv("POSTGRES_DB", "phishing")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}"


def get_engine(url: str | None = None) -> Engine:
    """Moteur SQLAlchemy vers PostgreSQL (ou l'URL donnée, ex. SQLite dans les tests)."""
    return create_engine(url or database_url())
