"""Verrou d'entraînement commun à POST /train et au réentraînement automatique."""

from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine

from phishing_detection.training import lock
from phishing_detection.training.lock import TRAINING_LOCK_ID, TrainingInProgressError


def fake_postgres_engine(acquired: bool) -> tuple[MagicMock, MagicMock]:
    """Moteur PostgreSQL simulé : pg_try_advisory_lock renvoie `acquired`."""
    connection = MagicMock()
    connection.execute.return_value.scalar.return_value = acquired
    engine = MagicMock()
    engine.dialect.name = "postgresql"
    engine.connect.return_value.__enter__.return_value = connection
    return engine, connection


def executed_sql(connection: MagicMock) -> list[str]:
    return [str(call.args[0]) for call in connection.execute.call_args_list]


def test_postgres_lock_is_taken_then_released():
    engine, connection = fake_postgres_engine(acquired=True)

    with lock.training_lock(engine):
        assert executed_sql(connection) == ["SELECT pg_try_advisory_lock(:lock_id)"]

    assert executed_sql(connection)[-1] == "SELECT pg_advisory_unlock(:lock_id)"
    assert connection.execute.call_args.args[1] == {"lock_id": TRAINING_LOCK_ID}
    assert not lock._local_lock.locked()


def test_postgres_lock_held_by_another_service_raises():
    engine, connection = fake_postgres_engine(acquired=False)

    with pytest.raises(TrainingInProgressError), lock.training_lock(engine):
        pytest.fail("ne doit pas entraîner")

    assert "pg_advisory_unlock" not in " ".join(executed_sql(connection))
    assert not lock._local_lock.locked()


def test_postgres_lock_released_when_training_fails():
    engine, connection = fake_postgres_engine(acquired=True)

    with pytest.raises(RuntimeError), lock.training_lock(engine):
        raise RuntimeError("échec de l'entraînement")

    assert executed_sql(connection)[-1] == "SELECT pg_advisory_unlock(:lock_id)"
    assert not lock._local_lock.locked()


@pytest.mark.parametrize("engine", [None, create_engine("sqlite://")])
def test_without_postgres_a_local_lock_is_used(engine):
    with lock.training_lock(engine):
        with pytest.raises(TrainingInProgressError), lock.training_lock(engine):
            pytest.fail("deuxième entraînement en même temps")

    with lock.training_lock(engine):  # relâché : on peut relancer
        pass
