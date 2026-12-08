"""TICKET-72 : /predict renvoie les explications du verdict (contrat C5).

Le @champion est remplacé par un vrai petit modèle scikit-learn entraîné ici (sans MLflow) ;
la base est une SQLite temporaire (tests/conftest.py).
"""

from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.inference.main import app

URLS = {
    "http://paypa1-secure-login.com/verify": 0,
    "http://192.168.10.4/bank/login.php?session=88213": 0,
    "http://secure-update-account.info/signin?id=88213&token=a8f3": 0,
    "http://apple-id-confirm.verify-user.xyz/login": 0,
    "https://www.google.com": 1,
    "https://www.wikipedia.org": 1,
    "https://github.com": 1,
    "https://www.lemonde.fr": 1,
}


def _client_with(model):
    x = pd.DataFrame([compute_features(url) for url in URLS], columns=FEATURE_NAMES)
    model.fit(x, list(URLS.values()))
    patcher = patch(
        "phishing_detection.inference.main.load_champion_model", return_value=(model, "7")
    )
    patcher.start()
    return patcher


@pytest.fixture
def client():
    model = Pipeline([("preprocessor", StandardScaler()), ("classifier", LogisticRegression())])
    patcher = _client_with(model)
    with TestClient(app) as test_client:
        yield test_client
    patcher.stop()


@pytest.mark.parametrize("url", ["http://paypa1-secure-login.com/verify", "https://www.google.com"])
def test_predict_returns_readable_explanations(client, url):
    response = client.post("/predict", json={"url": url})

    assert response.status_code == 200
    explanations = response.json()["explanations"]
    assert 1 <= len(explanations) <= 3
    for item in explanations:
        assert set(item) == {"feature", "message"}
        assert item["feature"] in FEATURE_NAMES
        assert item["message"]


def test_history_still_has_no_explanations(client):
    client.post("/predict", json={"url": "http://paypa1-secure-login.com/verify"})

    assert client.get("/history").json()[0]["explanations"] == []


def test_model_without_coefficients_gives_no_explanations():
    patcher = _client_with(DummyClassifier(strategy="most_frequent"))
    try:
        with TestClient(app) as client:
            response = client.post("/predict", json={"url": "https://example.com"})
    finally:
        patcher.stop()

    assert response.status_code == 200
    assert response.json()["explanations"] == []


def test_explanation_failure_does_not_break_the_prediction(client):
    with patch(
        "phishing_detection.inference.main.explain_prediction",
        side_effect=RuntimeError("bug dans les explications"),
    ):
        response = client.post("/predict", json={"url": "https://example.com"})

    assert response.status_code == 200
    assert response.json()["explanations"] == []
    assert response.json()["label"] in {"phishing", "legitimate"}


# --- Gradient boosting enregistré puis rechargé par MLflow (TICKET-95) ----------------

# Type d'arbre que skops (format de sauvegarde de MLflow 3) refuse sans autorisation explicite.
TREE_PREDICTOR = "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"


@pytest.fixture(scope="module")
def gradient_boosting_from_mlflow(tmp_path_factory):
    """Gradient boosting entraîné comme le fera train.py, sauvegardé puis rechargé par MLflow."""
    import mlflow.sklearn
    from sklearn.ensemble import HistGradientBoostingClassifier

    from phishing_detection.inference.explain import attach_reference
    from tests.inference.test_explain import _synthetic_urls

    urls, labels = _synthetic_urls(seed=1)
    x = pd.DataFrame([compute_features(url) for url in urls], columns=FEATURE_NAMES)
    model = Pipeline(
        [
            ("preprocessor", StandardScaler()),
            ("classifier", HistGradientBoostingClassifier(max_iter=300, random_state=0)),
        ]
    ).fit(x, labels)
    attach_reference(model, x)

    path = tmp_path_factory.mktemp("mlflow") / "model"
    mlflow.sklearn.save_model(
        model,
        str(path),
        skops_trusted_types=[TREE_PREDICTOR],
        pip_requirements=["scikit-learn"],  # évite l'inférence des dépendances, lente
    )
    return mlflow.sklearn.load_model(str(path))


def test_reference_survives_mlflow_round_trip(gradient_boosting_from_mlflow):
    from sklearn.ensemble import HistGradientBoostingClassifier

    from phishing_detection.inference.explain import REFERENCE_ATTRIBUTE

    model = gradient_boosting_from_mlflow
    assert isinstance(model.named_steps["classifier"], HistGradientBoostingClassifier)
    reference = getattr(model, REFERENCE_ATTRIBUTE)
    assert list(reference) == FEATURE_NAMES
    assert all(isinstance(value, float) for value in reference.values())


@pytest.mark.parametrize(
    ("url", "label"),
    [
        ("http://paypa1-secure-login.com/verify", "phishing"),
        ("https://www.wikipedia.org", "legitimate"),
    ],
)
def test_predict_explains_a_gradient_boosting_champion(gradient_boosting_from_mlflow, url, label):
    """/predict avec un @champion gradient boosting rechargé de MLflow : explications C5."""
    from phishing_detection.inference.explain import explain_prediction

    model = gradient_boosting_from_mlflow
    with patch("phishing_detection.inference.main.load_champion_model", return_value=(model, "8")):
        with TestClient(app) as client:
            response = client.post("/predict", json={"url": url})

    assert response.status_code == 200
    body = response.json()
    assert body["label"] == label
    assert 1 <= len(body["explanations"]) <= 3
    assert body["explanations"] == explain_prediction(model, compute_features(url), label)
