"""Un seul entraînement à la fois, entre l'API (POST /train) et le service drift.

Les deux tournent dans des conteneurs différents : un verrou Python ne suffit pas. On utilise
un verrou consultatif PostgreSQL (`pg_try_advisory_lock`) sur la base partagée : il est tenu par
la connexion pendant l'entraînement, puis relâché (aussi si le conteneur s'arrête, car
PostgreSQL le libère quand la connexion se ferme).

Sans PostgreSQL (tests SQLite, base indisponible), on retombe sur un verrou local au processus.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, text

# Identifiant arbitraire, le même dans tous les services.
TRAINING_LOCK_ID = 7_747_001

_local_lock = threading.Lock()


class TrainingInProgressError(RuntimeError):
    """Un autre entraînement (API ou réentraînement automatique) est déjà en cours."""


@contextmanager
def _local_training_lock() -> Iterator[None]:
    if not _local_lock.acquire(blocking=False):
        raise TrainingInProgressError("Un entraînement est déjà en cours")
    try:
        yield
    finally:
        _local_lock.release()


@contextmanager
def training_lock(engine: Engine | None) -> Iterator[None]:
    """Prend le verrou d'entraînement sans attendre ; lève TrainingInProgressError s'il est pris."""

    if engine is None or engine.dialect.name != "postgresql":
        with _local_training_lock():
            yield
        return

    with _local_training_lock(), engine.connect() as connection:
        acquired = connection.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": TRAINING_LOCK_ID}
        ).scalar()
        connection.commit()
        if not acquired:
            raise TrainingInProgressError("Un entraînement est déjà en cours")
        try:
            yield
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": TRAINING_LOCK_ID}
            )
            connection.commit()
