from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression

from phishing_detection.features import FEATURE_NAMES
from phishing_detection.inference.model import (
    check_feature_compatibility,
    load_champion_model,
    predict_url,
)


@patch("phishing_detection.inference.model.mlflow.sklearn.load_model")
@patch("phishing_detection.inference.model.MlflowClient")
@patch("phishing_detection.inference.model.mlflow.set_tracking_uri")
def test_load_champion_model(
    mock_tracking_uri,
    mock_client,
    mock_load_model,
    monkeypatch,
):
    monkeypatch.setenv(
        "MLFLOW_TRACKING_URI",
        "http://localhost:5000",
    )

    mock_model = MagicMock()

    mock_client.return_value.get_model_version_by_alias.return_value.version = "3"
    mock_load_model.return_value = mock_model

    model, version = load_champion_model()

    assert model is mock_model
    assert version == "3"

    mock_tracking_uri.assert_called_once_with("http://localhost:5000")

    mock_client.return_value.get_model_version_by_alias.assert_called_once_with(
        name="phishing-url-classifier",
        alias="champion",
    )

    mock_load_model.assert_called_once_with("models:/phishing-url-classifier/3")


@pytest.mark.parametrize(
    ("probability", "expected_label"),
    [
        (0.95, "phishing"),
        (0.10, "legitimate"),
        (0.50, "phishing"),
        (0.00, "legitimate"),
        (1.00, "phishing"),
    ],
)
def test_predict_url(probability, expected_label):
    model = MagicMock()

    model.classes_ = np.array([0, 1])

    model.predict_proba.return_value = np.array([[probability, 1 - probability]])

    result = predict_url(
        "https://www.google.com",
        model,
    )

    assert result["label"] == expected_label
    assert result["proba_phishing"] == pytest.approx(probability)


def test_features_order():
    model = MagicMock()

    model.classes_ = np.array([0, 1])
    model.predict_proba.return_value = np.array([[0.1, 0.9]])

    url = "https://www.google.com"

    predict_url(url, model)

    features = model.predict_proba.call_args.args[0]

    assert list(features.columns) == FEATURE_NAMES
    assert features.shape == (1, len(FEATURE_NAMES))

    assert features.iloc[0]["url_length"] == len(url)
    assert features.iloc[0]["num_dots"] == 2
    assert features.iloc[0]["is_https"] == 1


# ==========================================
# Compatibilité modèle / features de l'API
# ==========================================


def _fitted_on(columns: list[str]) -> LogisticRegression:
    """Petit modèle sklearn réel, entraîné sur un DataFrame avec ces colonnes."""
    x = pd.DataFrame(np.arange(len(columns) * 4).reshape(4, -1) % 3, columns=columns)
    return LogisticRegression().fit(x, [0, 1, 0, 1])


def test_model_on_current_features_is_accepted():
    check_feature_compatibility(_fitted_on(FEATURE_NAMES))


@pytest.mark.parametrize(
    "columns",
    [
        FEATURE_NAMES[:-1],  # une feature en moins (ancienne version)
        FEATURE_NAMES + ["num_at"],  # une feature que l'API ne calcule pas
        list(reversed(FEATURE_NAMES)),  # mêmes features, autre ordre
    ],
    ids=["feature-manquante", "feature-en-trop", "ordre-different"],
)
def test_model_on_other_features_is_refused(columns):
    with pytest.raises(RuntimeError, match="features de l'API"):
        check_feature_compatibility(_fitted_on(columns))


def test_model_without_column_names_is_accepted():
    """Un modèle entraîné sur un tableau numpy ne dit rien de ses colonnes : on le laisse passer."""
    model = LogisticRegression().fit(np.eye(len(FEATURE_NAMES))[:4], [0, 1, 0, 1])
    check_feature_compatibility(model)


@patch("phishing_detection.inference.model.mlflow.sklearn.load_model")
@patch("phishing_detection.inference.model.MlflowClient")
@patch("phishing_detection.inference.model.mlflow.set_tracking_uri")
def test_load_champion_model_refuses_incompatible_model(_uri, mock_client, mock_load, monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
    mock_client.return_value.get_model_version_by_alias.return_value.version = "4"
    mock_load.return_value = _fitted_on(FEATURE_NAMES[:-1])

    with pytest.raises(RuntimeError, match="Réentraîner"):
        load_champion_model()
