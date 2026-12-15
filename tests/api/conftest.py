"""Fixtures des tests de l'API (TICKET-64).

- Le modèle MLflow est remplacé par un faux modèle : aucun test ne contacte MLflow.
- La base est une SQLite temporaire par test (fixture `_isolated_database` de tests/conftest.py).
"""

from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient

from phishing_detection.inference.main import app

FAKE_MODEL_VERSION = "3"


def make_fake_model(proba_phishing: float = 0.93) -> MagicMock:
    """Faux modèle scikit-learn : classe 0 = phishing, classe 1 = légitime (contrat C4)."""
    model = MagicMock()
    model.classes_ = np.array([0, 1])
    model.predict_proba.return_value = np.array([[proba_phishing, 1 - proba_phishing]])
    return model


@pytest.fixture
def fake_model() -> MagicMock:
    return make_fake_model()


@pytest.fixture(autouse=True)
def _no_real_mlflow(fake_model):
    """Par défaut, le chargement du @champion renvoie le faux modèle."""

    with (
        patch(
            "phishing_detection.inference.main.load_champion_model",
            return_value=(fake_model, FAKE_MODEL_VERSION),
        ),
        patch(
            "phishing_detection.inference.model_manager.get_champion_version",
            return_value=FAKE_MODEL_VERSION,
        ),
        patch(
            "phishing_detection.inference.model_manager.load_model_version",
            return_value=fake_model,
        ),
    ):
        yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client