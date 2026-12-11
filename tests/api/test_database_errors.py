"""Tests de gestion des erreurs de base de données (TICKET-63)."""

from unittest.mock import patch

from sqlalchemy.exc import OperationalError

from phishing_detection.features import FEATURE_VERSION
from phishing_detection.inference.main import app
from phishing_detection.inference.model import PHISHING_THRESHOLD


def database_error():
    """Simule une erreur de connexion à PostgreSQL."""

    return OperationalError(
        statement=None,
        params=None,
        orig=ConnectionError("PostgreSQL indisponible"),
    )


def test_predict_database_unavailable(client):
    """La prédiction reste disponible même si la base est inaccessible."""

    engine = app.state.engine

    with patch.object(
        engine,
        "begin",
        side_effect=database_error(),
    ):
        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

    assert response.status_code == 200

    data = response.json()

    assert data["prediction_id"] is None
    assert data["label"] == "phishing"
    assert data["model_version"] == "3"


def test_history_database_unavailable(client):
    """L'historique renvoie 503 lorsque la base est inaccessible."""

    engine = app.state.engine

    with patch.object(
        engine,
        "connect",
        side_effect=database_error(),
    ):
        response = client.get("/history")

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Base de données indisponible",
    }


def test_feedback_database_unavailable(client):
    """Le feedback renvoie 503 lorsque la base est inaccessible."""

    engine = app.state.engine

    with patch.object(
        engine,
        "begin",
        side_effect=database_error(),
    ):
        response = client.post(
            "/feedback",
            json={
                "prediction_id": 1,
                "correct": False,
            },
        )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Base de données indisponible",
    }


def test_health_database_unavailable(client):
    """La santé du modèle ne dépend pas de PostgreSQL."""

    engine = app.state.engine

    with (
        patch.object(
            engine,
            "connect",
            side_effect=database_error(),
        ),
        patch.object(
            engine,
            "begin",
            side_effect=database_error(),
        ),
    ):
        response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "ok",
        "model_version": "3",
        "feature_version": FEATURE_VERSION,
        "phishing_threshold": PHISHING_THRESHOLD,
    }


def test_database_recovery(client):
    """Les prédictions sont enregistrées après le retour de la base."""

    engine = app.state.engine

    with patch.object(
        engine,
        "begin",
        side_effect=database_error(),
    ):
        response = client.post(
            "/predict",
            json={"url": "https://example.com"},
        )

        assert response.status_code == 200
        assert response.json()["prediction_id"] is None

    # La base est de nouveau accessible.
    response = client.post(
        "/predict",
        json={"url": "https://example.com"},
    )

    assert response.status_code == 200

    prediction_id = response.json()["prediction_id"]

    assert isinstance(prediction_id, int)
    assert prediction_id > 0

    response = client.get("/history")

    assert response.status_code == 200

    assert any(
        item["prediction_id"] == prediction_id
        for item in response.json()
    )

    response = client.post(
        "/feedback",
        json={
            "prediction_id": prediction_id,
            "correct": True,
        },
    )

    assert response.status_code == 201