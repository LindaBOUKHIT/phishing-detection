"""Connexion PostgreSQL et tables du contrat C6, partagées par l'API et le monitoring.

- `predictions` : une ligne par appel à `/predict` (TICKET-47) ;
- `feedback` : retours « le modèle s'est trompé » (TICKET-74) ;
- `drift` : résultats d'Evidently, lus par Grafana (TICKET-66).

Les tables sont créées au démarrage de l'API si elles n'existent pas (`create_tables`).
"""

from __future__ import annotations

import os

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Engine,
    Float,
    ForeignKey,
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

predictions_table = Table(
    "predictions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("url", Text, nullable=False),
    # sortie de compute_features (C2) ; JSONB sous PostgreSQL, JSON ailleurs (tests SQLite)
    Column("features", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("label", Text, nullable=False),  # 'phishing' ou 'legitimate'
    Column("proba_phishing", Float, nullable=False),
    Column("model_version", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

feedback_table = Table(
    "feedback",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("prediction_id", Integer, ForeignKey("predictions.id"), nullable=False),
    Column("correct", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

drift_table = Table(
    "drift",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("feature", Text, nullable=False),  # nom de la feature, ou 'dataset'
    Column("drift_score", Float, nullable=False),
    Column("is_drifted", Boolean, nullable=False),
    Column("computed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

# Tables dont l'API est responsable (la table drift est créée par le monitoring).
API_TABLES = [predictions_table, feedback_table]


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
    return create_engine(url or database_url(), pool_pre_ping=True)


def create_tables(engine: Engine) -> None:
    """Crée les tables de l'API si elles n'existent pas encore (contrat C6)."""
    metadata.create_all(engine, tables=API_TABLES, checkfirst=True)
