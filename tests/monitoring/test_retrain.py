"""Tests du réentraînement automatique (TICKET-77), sans MLflow réel ni entraînement."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from phishing_detection.monitoring import drift
from phishing_detection.monitoring import retrain as module
from phishing_detection.monitoring.drift import DriftResult
from phishing_detection.monitoring.retrain import (
    DRIFT_TRIGGER,
    TRIGGER_TAG,
    last_retrain_at,
    maybe_retrain,
    retrain,
)

NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def make_config(auto_retrain=True, cooldown_hours=24):
    return {
        "mlflow": {
            "experiment": "phishing-detection",
            "registered_model": "phishing-url-classifier",
            "champion_alias": "champion",
            "challenger_alias": "challenger",
        },
        "monitoring": {
            "drift_threshold": 0.3,
            "auto_retrain": auto_retrain,
            "retrain_cooldown_hours": cooldown_hours,
        },
    }


def make_client(last_run_at=None):
    """Faux MlflowClient : un éventuel dernier run « drift », et la version -> run."""
    client = MagicMock()
    client.get_experiment_by_name.return_value = SimpleNamespace(experiment_id="1")
    runs = []
    if last_run_at is not None:
        start_ms = int(last_run_at.timestamp() * 1000)
        runs = [SimpleNamespace(info=SimpleNamespace(start_time=start_ms))]
    client.search_runs.return_value = runs
    client.get_model_version.return_value = SimpleNamespace(run_id="run-42")
    return client


def make_trainer(version="7", promoted=True):
    trainer = MagicMock(return_value=(version, promoted))
    return trainer


# ---------- quand réentraîner ----------


def test_no_drift_no_retrain():
    trainer = make_trainer()
    outcome = maybe_retrain(make_config(), False, now=NOW, client=make_client(), trainer=trainer)
    assert not outcome.retrained
    trainer.assert_not_called()


def test_disabled_in_config_no_retrain():
    trainer = make_trainer()
    outcome = maybe_retrain(
        make_config(auto_retrain=False), True, now=NOW, client=make_client(), trainer=trainer
    )
    assert not outcome.retrained
    assert "désactivé" in outcome.reason
    trainer.assert_not_called()


def test_drift_and_never_retrained_retrains():
    trainer = make_trainer(version="7", promoted=True)
    client = make_client(last_run_at=None)

    outcome = maybe_retrain(make_config(), True, now=NOW, client=client, trainer=trainer)

    assert outcome.retrained and outcome.promoted and outcome.version == "7"
    assert outcome.reason == "version 7 -> @champion"
    trainer.assert_called_once()
    # le run est marqué : c'est lui que la pause retrouvera
    client.set_tag.assert_called_once_with("run-42", TRIGGER_TAG, DRIFT_TRIGGER)


def test_cooldown_blocks_a_second_retrain():
    trainer = make_trainer()
    client = make_client(last_run_at=NOW - timedelta(hours=3))

    outcome = maybe_retrain(
        make_config(cooldown_hours=24), True, now=NOW, client=client, trainer=trainer
    )

    assert not outcome.retrained
    assert outcome.reason.startswith("pause jusqu'à")
    trainer.assert_not_called()


def test_retrains_again_after_cooldown():
    trainer = make_trainer(promoted=False)
    client = make_client(last_run_at=NOW - timedelta(hours=25))

    outcome = maybe_retrain(
        make_config(cooldown_hours=24), True, now=NOW, client=client, trainer=trainer
    )

    assert outcome.retrained and not outcome.promoted
    assert outcome.reason.endswith("@challenger")  # pas meilleur : le champion reste


def test_cooldown_only_counts_drift_runs():
    client = make_client()
    last_retrain_at(client, make_config())
    filter_string = client.search_runs.call_args.kwargs["filter_string"]
    assert filter_string == f"tags.{TRIGGER_TAG} = '{DRIFT_TRIGGER}'"


def test_no_experiment_yet_means_never_retrained():
    client = make_client()
    client.get_experiment_by_name.return_value = None
    assert last_retrain_at(client, make_config()) is None


# ---------- ce que fait le réentraînement ----------


def test_retrain_uses_the_bootstrap_dataset(monkeypatch):
    monkeypatch.setattr(module, "TRAINING_DATASET_VERSION", "v1")
    trainer = make_trainer()
    config = make_config()

    retrain(config, client=make_client(), trainer=trainer)

    trainer.assert_called_once_with(config, dataset_version="v1")


def test_missing_tracking_uri_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    with pytest.raises(ValueError, match="MLFLOW_TRACKING_URI"):
        maybe_retrain(make_config(), True, now=NOW, trainer=make_trainer())


# ---------- branchement dans le calcul de dérive ----------


def _result(is_drifted):
    return DriftResult(
        features=[],
        drift_share=1.0 if is_drifted else 0.0,
        is_drifted=is_drifted,
        reference_rows=10,
        current_rows=10,
    )


def test_drift_run_triggers_retrain(monkeypatch):
    called = MagicMock(return_value=module.RetrainOutcome(True, "version 7 -> @champion"))
    monkeypatch.setattr(module, "maybe_retrain", called)

    drift._maybe_retrain(make_config(), _result(True))

    called.assert_called_once()


def test_drift_run_skips_retrain_when_no_drift(monkeypatch):
    called = MagicMock()
    monkeypatch.setattr(module, "maybe_retrain", called)

    drift._maybe_retrain(make_config(), _result(False))

    called.assert_not_called()


def test_retrain_failure_never_stops_monitoring(monkeypatch):
    monkeypatch.setattr(module, "maybe_retrain", MagicMock(side_effect=RuntimeError("MLflow down")))

    drift._maybe_retrain(make_config(), _result(True))  # ne lève pas


def test_drift_waits_when_api_training_is_running():
    """POST /train tient le verrou : le réentraînement automatique ne se lance pas."""
    from phishing_detection.training.lock import training_lock

    trainer = make_trainer()

    with training_lock(None):
        outcome = maybe_retrain(make_config(), True, now=NOW, client=make_client(), trainer=trainer)

    assert not outcome.retrained
    assert outcome.reason == "entraînement déjà en cours"
    trainer.assert_not_called()


def test_drift_passes_its_engine_to_the_lock(monkeypatch):
    called = MagicMock(return_value=module.RetrainOutcome(False, "pas de dérive"))
    monkeypatch.setattr(module, "maybe_retrain", called)
    engine = object()

    drift._maybe_retrain(make_config(), _result(True), engine)

    assert called.call_args.kwargs["engine"] is engine
