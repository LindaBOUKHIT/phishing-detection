"""Tests de POST /train (entraînement et décision de promotion).

Aucun test ne contacte MLflow ni S3 : train_and_register est remplacé par un faux.
"""

from unittest.mock import MagicMock, patch

import pytest

from phishing_detection.inference import main
from phishing_detection.training import lock
from phishing_detection.training.register import TrainingResult

THRESHOLDS = {"min_accuracy": 0.80, "min_f1": 0.75}


def make_result(promoted: bool, accuracy: float = 0.87, f1: float = 0.82) -> TrainingResult:
    return TrainingResult(
        version="7",
        promoted=promoted,
        run_id="abc123",
        alias="champion" if promoted else "challenger",
        metrics={"accuracy": accuracy, "f1": f1},
        champion_f1=0.80,
        comparison_status="compared",
        thresholds=dict(THRESHOLDS),
    )


@pytest.fixture
def fake_training():
    with patch("phishing_detection.inference.main.train_and_register") as trainer:
        yield trainer


def test_train_promoted_returns_contract(client, fake_training):
    fake_training.return_value = make_result(promoted=True)

    def load_new_champion(manager):
        manager.set_model(MagicMock(), "7")

    with patch.object(main.ModelManager, "refresh", autospec=True) as refresh:
        refresh.side_effect = load_new_champion
        response = client.post("/train", json={"dataset_version": "v1"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "promoted"
    assert body["serving_model_version"] == "7"
    assert body["serving_updated"] is True
    assert body["run_id"] == "abc123"
    assert body["model_version"] == "7"
    assert body["alias"] == "champion"
    assert body["metrics"]["f1"] == pytest.approx(0.82)
    assert body["thresholds"] == THRESHOLDS
    assert "nouveau modèle servi" in body["decision"]
    refresh.assert_called_once()  # le nouveau champion est chargé tout de suite
    fake_training.assert_called_once()
    assert fake_training.call_args.kwargs["dataset_version"] == "v1"
    assert fake_training.call_args.kwargs["tags"] == {"trigger": "api"}


def test_train_promoted_but_reload_failed_says_so(client, fake_training):
    """Promu dans MLflow, mais l'API n'a pas pu charger le modèle : la réponse le dit."""
    fake_training.return_value = make_result(promoted=True)

    with patch.object(main.ModelManager, "refresh", side_effect=RuntimeError("MLflow down")):
        body = client.post("/train").json()

    assert body["status"] == "promoted"
    assert body["serving_updated"] is False
    assert body["serving_model_version"] == "3"  # toujours l'ancien modèle servi
    assert "pas encore chargé par l'API" in body["decision"]
    assert client.get("/health").json()["model_version"] == "3"


def test_train_rejected_keeps_serving_model(client, fake_training):
    fake_training.return_value = make_result(promoted=False, accuracy=0.70, f1=0.60)

    with patch.object(main.ModelManager, "refresh") as refresh:
        response = client.post("/train")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rejected"
    assert body["alias"] == "challenger"
    assert "Seuils non atteints" in body["decision"]
    assert body["serving_model_version"] == "3"  # le modèle servi n'a pas changé
    refresh.assert_not_called()


def test_train_above_thresholds_but_not_better_than_champion(client, fake_training):
    fake_training.return_value = make_result(promoted=False)

    response = client.post("/train")

    assert response.json()["decision"].startswith("Seuils atteints mais pas meilleur")


def test_train_default_dataset_is_v1(client, fake_training):
    fake_training.return_value = make_result(promoted=False)

    client.post("/train")

    assert fake_training.call_args.kwargs["dataset_version"] == "v1"


def test_train_rejects_unknown_dataset(client, fake_training):
    response = client.post("/train", json={"dataset_version": "v9"})

    assert response.status_code == 422
    fake_training.assert_not_called()


def test_train_failure_returns_500(client, fake_training):
    fake_training.side_effect = RuntimeError("S3 injoignable")

    response = client.post("/train")

    assert response.status_code == 500
    assert "Échec de l'entraînement" in response.json()["detail"]
    assert not lock._local_lock.locked()  # le verrou est bien relâché


def test_train_without_mlflow_returns_503(client, fake_training):
    fake_training.side_effect = ValueError("Définir MLFLOW_TRACKING_URI")

    response = client.post("/train")

    assert response.status_code == 503


def test_train_without_database_returns_503(client, fake_training, monkeypatch):
    """Sans PostgreSQL, pas de verrou partagé avec le drift : /train refuse."""
    monkeypatch.setattr(client.app.state, "engine", None)

    response = client.post("/train")

    assert response.status_code == 503
    assert "Base de données indisponible" in response.json()["detail"]
    fake_training.assert_not_called()


def test_train_already_running_returns_409(client, fake_training):
    """Un entraînement en cours (ici : le réentraînement automatique) bloque /train."""
    with lock.training_lock(None):
        response = client.post("/train")

    assert response.status_code == 409
    fake_training.assert_not_called()


def test_train_requires_key_when_configured(client, fake_training, monkeypatch):
    fake_training.return_value = make_result(promoted=False)
    monkeypatch.setenv("TRAIN_API_KEY", "secret-de-test")

    assert client.post("/train").status_code == 401
    assert client.post("/train", headers={"X-API-Key": "mauvaise"}).status_code == 401
    assert client.post("/train", headers={"X-API-Key": "secret-de-test"}).status_code == 200
