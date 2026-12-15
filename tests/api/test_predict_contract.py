"""TICKET-64 : /predict répond toujours au format du contrat C5.

Compléments aux tests de test_predict.py : URLs invalides ou atypiques, limites de taille,
règle du seuil, features envoyées au modèle. Faux modèle et base SQLite (voir conftest.py).
"""

import numpy as np
import pandas as pd
import pytest

from phishing_detection.features import FEATURE_NAMES
from phishing_detection.inference.model import PHISHING_THRESHOLD

C5_KEYS = {"prediction_id", "url", "label", "proba_phishing", "model_version", "explanations"}
MAX_URL_LENGTH = 2048


def assert_c5_response(data: dict, url: str) -> None:
    assert set(data) == C5_KEYS
    assert data["url"] == url
    assert data["label"] in {"phishing", "legitimate"}
    assert 0.0 <= data["proba_phishing"] <= 1.0
    assert isinstance(data["model_version"], str)
    assert isinstance(data["explanations"], list)


# --- Corps de requête invalides : 422, et le modèle n'est jamais appelé --------------


@pytest.mark.parametrize(
    "body",
    [
        {"url": 123},
        {"url": ["https://example.com"]},
        {"url": {"href": "https://example.com"}},
        {"adresse": "https://example.com"},
        [],
        "https://example.com",
    ],
    ids=["nombre", "liste", "objet", "mauvais-champ", "liste-vide", "texte-brut"],
)
def test_invalid_body_is_rejected_without_calling_the_model(client, fake_model, body):
    response = client.post("/predict", json=body)

    assert response.status_code == 422
    assert "detail" in response.json()
    fake_model.predict_proba.assert_not_called()


def test_non_json_body_is_rejected(client, fake_model):
    response = client.post(
        "/predict", content="url=https://example.com", headers={"Content-Type": "text/plain"}
    )

    assert response.status_code == 422
    fake_model.predict_proba.assert_not_called()


@pytest.mark.parametrize("url", ["", "   ", "\t\n"], ids=["vide", "espaces", "blancs"])
def test_empty_url_is_rejected_without_calling_the_model(client, fake_model, url):
    response = client.post("/predict", json={"url": url})

    assert response.status_code == 422
    fake_model.predict_proba.assert_not_called()


# --- Limites de taille ---------------------------------------------------------------


def test_url_at_max_length_is_accepted(client):
    url = "https://example.com/" + "a" * (MAX_URL_LENGTH - len("https://example.com/"))
    assert len(url) == MAX_URL_LENGTH

    response = client.post("/predict", json={"url": url})

    assert response.status_code == 200
    assert_c5_response(response.json(), url)


def test_url_over_max_length_is_rejected(client, fake_model):
    url = "https://example.com/" + "a" * (MAX_URL_LENGTH - len("https://example.com/") + 1)

    assert client.post("/predict", json={"url": url}).status_code == 422
    fake_model.predict_proba.assert_not_called()


# --- URLs mal formées ou atypiques : l'analyse est lexicale, l'API répond en C5 --------


@pytest.mark.parametrize(
    "url",
    [
        "pas une url",
        "http://",
        "example.com",
        "http://192.168.0.1/login",
        "https://[bad",
        "https://école.fr/connexion",
        "javascript:alert(1)",
        "https://example.com/%00%FF?x=<script>",
    ],
)
def test_malformed_url_still_gets_a_c5_answer(client, url):
    response = client.post("/predict", json={"url": url})

    assert response.status_code == 200
    assert_c5_response(response.json(), url)


# --- Règle du seuil (config.yaml : inference.phishing_threshold) ----------------------


@pytest.mark.parametrize(
    ("proba", "expected"),
    [
        (PHISHING_THRESHOLD, "phishing"),
        (PHISHING_THRESHOLD - 0.01, "legitimate"),
        (1.0, "phishing"),
        (0.0, "legitimate"),
    ],
)
def test_label_follows_the_threshold(client, fake_model, proba, expected):
    fake_model.predict_proba.return_value = np.array([[proba, 1 - proba]])

    data = client.post("/predict", json={"url": "https://example.com"}).json()

    assert data["label"] == expected
    assert data["proba_phishing"] == pytest.approx(proba)


def test_phishing_proba_uses_classes_order(client, fake_model):
    """Si le modèle range ses classes [1, 0], la proba phishing est bien celle de la classe 0."""
    fake_model.classes_ = np.array([1, 0])
    fake_model.predict_proba.return_value = np.array([[0.2, 0.8]])

    data = client.post("/predict", json={"url": "https://example.com"}).json()

    assert data["proba_phishing"] == pytest.approx(0.8)
    assert data["label"] == "phishing"


# --- Features envoyées au modèle : mêmes noms et même ordre qu'à l'entraînement -------


def test_model_receives_feature_names_in_training_order(client, fake_model):
    client.post("/predict", json={"url": "https://example.com"})

    (features,), _ = fake_model.predict_proba.call_args
    assert isinstance(features, pd.DataFrame)
    assert list(features.columns) == FEATURE_NAMES
    assert len(features) == 1
