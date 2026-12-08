from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient

from phishing_detection.inference.main import app

# ==========================================
# CONFIGURATION DES TESTS
# ==========================================


@pytest.fixture
def client():
    model = MagicMock()

    model.classes_ = np.array([0, 1])
    model.predict_proba.return_value = np.array([[0.93, 0.07]])

    with patch(
        "phishing_detection.inference.main.load_champion_model",
        return_value=(model, "3"),
    ):
        with TestClient(app) as test_client:
            yield test_client


# ==========================================
# TEST 1 : HEALTH
# ==========================================


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "ok",
        "model_version": "3",
    }


# ==========================================
# TEST 2 : PREDICTION PHISHING
# ==========================================


def test_predict(client):
    url = "https://example.com"

    response = client.post(
        "/predict",
        json={"url": url},
    )

    assert response.status_code == 200

    data = response.json()

    assert isinstance(data["prediction_id"], int)
    assert data["prediction_id"] > 0
    assert data["url"] == url
    assert data["label"] == "phishing"
    assert data["proba_phishing"] == pytest.approx(0.93)
    assert data["model_version"] == "3"
    assert data["explanations"] == []

    assert set(data.keys()) == {
        "prediction_id",
        "url",
        "label",
        "proba_phishing",
        "model_version",
        "explanations",
    }


# ==========================================
# TEST 3 : PREDICTION LEGITIMATE
# ==========================================


def test_predict_legitimate(client):
    app.state.model.predict_proba.return_value = np.array([[0.10, 0.90]])

    response = client.post(
        "/predict",
        json={"url": "https://www.google.com"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["label"] == "legitimate"
    assert data["proba_phishing"] == pytest.approx(0.10)


# ==========================================
# TEST 4 : URL VIDE
# ==========================================


def test_predict_empty_url(client):
    response = client.post(
        "/predict",
        json={"url": ""},
    )

    assert response.status_code == 422


# ==========================================
# TEST 5 : URL AVEC UNIQUEMENT DES ESPACES
# ==========================================


def test_predict_blank_url(client):
    response = client.post(
        "/predict",
        json={"url": "   "},
    )

    assert response.status_code == 422


# ==========================================
# TEST 6 : CHAMP URL MANQUANT
# ==========================================


def test_predict_missing_url(client):
    response = client.post(
        "/predict",
        json={},
    )

    assert response.status_code == 422


# ==========================================
# TEST 7 : URL TROP LONGUE
# ==========================================


def test_predict_long_url(client):
    response = client.post(
        "/predict",
        json={"url": "https://example.com/" + "a" * 2048},
    )

    assert response.status_code == 422


# ==========================================
# TEST 8 : URL NULL
# ==========================================


def test_predict_null_url(client):
    response = client.post(
        "/predict",
        json={"url": None},
    )

    assert response.status_code == 422


# ==========================================
# TEST 9 : MODELE CHAMPION INDISPONIBLE
# ==========================================


def test_model_unavailable():
    with patch(
        "phishing_detection.inference.main.load_champion_model",
        side_effect=RuntimeError("MLflow indisponible"),
    ):
        with TestClient(app) as client:
            response = client.post(
                "/predict",
                json={"url": "https://example.com"},
            )

            assert response.status_code == 503

            assert response.json() == {
                "detail": "Modèle indisponible",
            }


# ==========================================
# TEST 10 : HEALTH SANS MODELE
# ==========================================


def test_health_model_unavailable():
    with patch(
        "phishing_detection.inference.main.load_champion_model",
        side_effect=RuntimeError("MLflow indisponible"),
    ):
        with TestClient(app) as client:
            response = client.get("/health")

            assert response.status_code == 503


# ==========================================
# TEST 11 : ERREUR INTERNE DE PREDICTION
# ==========================================


def test_prediction_error(client):
    app.state.model.predict_proba.side_effect = RuntimeError("Erreur interne du modèle")

    response = client.post(
        "/predict",
        json={"url": "https://example.com"},
    )

    assert response.status_code == 500

    assert response.json() == {
        "detail": "Erreur pendant la prédiction",
    }
def test_cors_preflight():
    with TestClient(app) as client:
        response = client.options(
            "/predict",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

        assert response.status_code == 200
        assert (
            response.headers["access-control-allow-origin"]
            == "http://localhost:5173"
        )