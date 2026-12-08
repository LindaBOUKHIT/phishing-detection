"""Tests du rechargement automatique du champion (TICKET-63)."""

import time
from threading import Event
from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from phishing_detection.inference import main, model_manager
from phishing_detection.inference.model import (
    ChampionNotFoundError,
    MLflowUnavailableError,
    ModelLoadingError,
)


def make_model(probability):
    """Crée un faux modèle avec une probabilité de phishing définie."""

    model = MagicMock()
    model.classes_ = np.array([0, 1])
    model.predict_proba.return_value = np.array(
        [[probability, 1 - probability]]
    )

    return model


def wait_for_version(client, version, timeout=5):
    """Attend que l'API serve la version attendue."""

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        response = client.get("/health")

        if (
            response.status_code == 200
            and response.json()["model_version"] == version
        ):
            return

        time.sleep(0.02)

    pytest.fail(
        f"La version {version} n'a pas été chargée dans le délai prévu"
    )


@pytest.fixture
def reload_registry(monkeypatch):
    """Simule le registre MLflow et accélère le rechargement."""

    get_version = MagicMock(return_value="3")
    load_model = MagicMock(return_value=make_model(0.10))

    monkeypatch.setattr(
        main,
        "RELOAD_INTERVAL_SECONDS",
        0.05,
    )

    monkeypatch.setattr(
        model_manager,
        "get_champion_version",
        get_version,
    )

    monkeypatch.setattr(
        model_manager,
        "load_model_version",
        load_model,
    )

    return get_version, load_model


def test_automatic_champion_reload(reload_registry):
    """L'API utilise automatiquement le nouveau champion."""

    get_version, load_model = reload_registry

    with TestClient(main.app) as client:
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"
        assert response.json()["label"] == "phishing"

        # Promotion d'un nouveau champion.
        get_version.return_value = "4"

        wait_for_version(client, "4")

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200

        data = response.json()

        assert data["model_version"] == "4"
        assert data["label"] == "legitimate"
        assert data["proba_phishing"] == pytest.approx(0.10)

        load_model.assert_called_once_with("4")


def test_unchanged_champion_not_reloaded(reload_registry):
    """Ne télécharge pas une nouvelle fois un modèle inchangé."""

    get_version, load_model = reload_registry

    checked = Event()

    def same_version():
        checked.set()
        return "3"

    get_version.side_effect = same_version

    with TestClient(main.app) as client:
        assert checked.wait(timeout=5)

        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        load_model.assert_not_called()


def test_mlflow_failure_keeps_active_model(reload_registry):
    """Conserve le modèle actif si MLflow devient inaccessible."""

    get_version, load_model = reload_registry

    checked = Event()

    def unavailable():
        checked.set()
        raise MLflowUnavailableError("MLflow indisponible")

    get_version.side_effect = unavailable

    with TestClient(main.app) as client:
        assert checked.wait(timeout=5)

        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        load_model.assert_not_called()


def test_missing_champion_keeps_active_model(reload_registry):
    """Conserve le modèle actif si l'alias champion disparaît."""

    get_version, load_model = reload_registry

    checked = Event()

    def missing_champion():
        checked.set()
        raise ChampionNotFoundError("Aucun champion disponible")

    get_version.side_effect = missing_champion

    with TestClient(main.app) as client:
        assert checked.wait(timeout=5)

        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        load_model.assert_not_called()


def test_failed_download_keeps_active_model(reload_registry):
    """Conserve le modèle actif si le nouveau téléchargement échoue."""

    get_version, load_model = reload_registry

    attempted = Event()

    def failed_download(version):
        attempted.set()
        raise ModelLoadingError(
            f"Impossible de charger la version {version}"
        )

    get_version.return_value = "4"
    load_model.side_effect = failed_download

    with TestClient(main.app) as client:
        assert attempted.wait(timeout=5)

        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["model_version"] == "3"

        load_model.assert_any_call("4")


def test_recovery_after_missing_champion(
    reload_registry,
    monkeypatch,
):
    """Récupère automatiquement un champion après un démarrage sans modèle."""

    get_version, load_model = reload_registry

    monkeypatch.setattr(
        main,
        "load_champion_model",
        MagicMock(
            side_effect=ChampionNotFoundError(
                "Aucun champion disponible"
            )
        ),
    )

    get_version.side_effect = ChampionNotFoundError(
        "Aucun champion disponible"
    )

    with TestClient(main.app) as client:
        response = client.get("/health")

        assert response.status_code == 503
        assert response.json() == {
            "detail": "Modèle indisponible",
        }

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 503

        # Un champion devient disponible.
        get_version.return_value = "4"
        get_version.side_effect = None

        wait_for_version(client, "4")

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["model_version"] == "4"
        assert response.json()["label"] == "legitimate"

        load_model.assert_called_once_with("4")


def test_prediction_available_during_reload(reload_registry):
    """L'ancien modèle reste disponible pendant le téléchargement."""

    get_version, load_model = reload_registry

    loading_started = Event()
    allow_loading = Event()

    def slow_loading(version):
        loading_started.set()

        if not allow_loading.wait(timeout=5):
            raise TimeoutError("Chargement trop long")

        return make_model(0.10)

    load_model.side_effect = slow_loading

    with TestClient(main.app) as client:
        get_version.return_value = "4"

        try:
            assert loading_started.wait(timeout=5)

            response = client.get("/health")

            assert response.status_code == 200
            assert response.json()["model_version"] == "3"

            response = client.post(
                "/predict",
                json={"url": "https://example.com"},
            )

            assert response.status_code == 200
            assert response.json()["model_version"] == "3"
            assert response.json()["label"] == "phishing"

        finally:
            allow_loading.set()

        wait_for_version(client, "4")

        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["model_version"] == "4"
        assert response.json()["label"] == "legitimate"