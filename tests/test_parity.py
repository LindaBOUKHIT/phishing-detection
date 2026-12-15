"""Training-serving parity tests (TICKET-62)."""

import json
from pathlib import Path

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sqlalchemy import select

from phishing_detection.config import load_config
from phishing_detection.data.privacy import mask_url
from phishing_detection.db import predictions_table
from phishing_detection.features import FEATURE_NAMES
from phishing_detection.inference import main as api
from phishing_detection.training import train as training

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "parity_urls.json"

MODEL_VERSION = "62"

EXPECTED_URL_COUNT = 34
EXPECTED_CLASS_COUNTS = {
    0: 17,
    1: 17,
}


@pytest.fixture
def parity_dataset():
    """Load real PhiUSIIL URLs and synthetic edge cases."""
    dataset = pd.DataFrame(json.loads(FIXTURE_PATH.read_text(encoding="utf-8")))

    assert len(dataset) == EXPECTED_URL_COUNT
    assert dataset["URL"].nunique() == EXPECTED_URL_COUNT
    assert dataset["label"].value_counts().to_dict() == EXPECTED_CLASS_COUNTS

    return dataset


@pytest.fixture(
    params=["logistic_regression", "hist_gradient_boosting"],
    ids=["LogisticRegression", "HistGradientBoosting"],
)
def parity_context(parity_dataset, tmp_path, monkeypatch, request):
    """Train a real model and capture training features."""

    config = load_config()

    # Sélection du modèle à tester
    # Choisi via config.yaml, comme en production (TICKET-58).
    if request.param == "hist_gradient_boosting":
        expected_classifier = HistGradientBoostingClassifier
        config["model"] = {
            "name": "hist_gradient_boosting",
            "params": {"max_iter": 50, "min_samples_leaf": 2},
        }
    else:
        expected_classifier = LogisticRegression
        config["model"] = {"name": "logistic_regression", "params": {}}

    training_features = {}

    original_compute_features = training.compute_features

    def capture_features(url):
        features = original_compute_features(url)
        training_features[url] = features.copy()
        return features

    monkeypatch.setattr(
        training,
        "compute_features",
        capture_features,
    )

    # Entraînement avec le véritable pipeline
    model, _ = training.train(parity_dataset, config)

    assert isinstance(
        model.named_steps["classifier"],
        expected_classifier,
    )

    assert list(model.feature_names_in_) == FEATURE_NAMES
    assert len(training_features) == len(parity_dataset)

    # Sérialisation du pipeline complet
    model_path = tmp_path / "parity_model.joblib"
    joblib.dump(model, model_path)

    # Chargement indépendant du modèle
    direct_model = joblib.load(model_path)

    # L'API charge le même artefact sans serveur MLflow
    monkeypatch.setattr(
        api,
        "load_champion_model",
        lambda: (joblib.load(model_path), MODEL_VERSION),
    )

    with TestClient(api.app) as client:
        yield {
            "client": client,
            "model": direct_model,
            "features": training_features,
            "dataset": parity_dataset,
            "config": config,
        }


def test_training_serving_parity(parity_context):
    """Check feature and prediction parity for all fixture URLs."""

    client = parity_context["client"]
    model = parity_context["model"]
    training_features = parity_context["features"]
    dataset = parity_context["dataset"]
    config = parity_context["config"]

    threshold = config["inference"]["phishing_threshold"]

    phishing_index = list(model.classes_).index(0)

    assert "preprocessor" in model.named_steps

    for url in dataset["URL"]:
        # 1. Features réellement calculées à l'entraînement
        expected_features = training_features[url]

        assert set(expected_features) == set(FEATURE_NAMES)

        # 2. Prédiction directe avec le modèle rechargé
        features_df = pd.DataFrame(
            [expected_features],
            columns=model.feature_names_in_,
        )

        expected_probability = float(model.predict_proba(features_df)[0][phishing_index])

        expected_label = "phishing" if expected_probability >= threshold else "legitimate"

        # 3. Prédiction via le véritable endpoint
        response = client.post(
            "/predict",
            json={"url": url},
        )

        assert response.status_code == 200

        result = response.json()

        # 4. Vérification du contrat API : l'URL renvoyée est masquée (TICKET-92),
        # mais la prédiction et les features restent calculées sur l'URL complète.
        assert result["url"] == mask_url(url)
        assert result["model_version"] == MODEL_VERSION
        assert result["prediction_id"] is not None

        # 5. Parité des prédictions
        assert result["label"] == expected_label

        assert result["proba_phishing"] == pytest.approx(
            expected_probability,
            rel=1e-9,
            abs=1e-12,
        )

        # 6. Récupération des features réellement
        # calculées par l'API et enregistrées en base
        with api.app.state.engine.connect() as connection:
            row = (
                connection.execute(
                    select(predictions_table).where(
                        predictions_table.c.id == result["prediction_id"]
                    )
                )
                .mappings()
                .one()
            )

        # 7. Parité des features
        assert row["features"] == expected_features
        assert row["url"] == mask_url(url)  # jamais de donnée perso en base (TICKET-92)
        assert set(row["features"]) == set(FEATURE_NAMES)
