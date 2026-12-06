
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from phishing_detection.features import FEATURE_NAMES
from phishing_detection.inference.model import (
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

    mock_tracking_uri.assert_called_once_with(
        "http://localhost:5000"
    )

    mock_client.return_value.get_model_version_by_alias.assert_called_once_with(
        name="phishing-url-classifier",
        alias="champion",
    )

    mock_load_model.assert_called_once_with(
        "models:/phishing-url-classifier/3"
    )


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

    model.predict_proba.return_value = np.array(
        [[probability, 1 - probability]]
    )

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
    assert features.shape == (1, 3)

    assert features.iloc[0]["url_length"] == len(url)
    assert features.iloc[0]["num_dots"] == 2
    assert features.iloc[0]["is_https"] == 1
