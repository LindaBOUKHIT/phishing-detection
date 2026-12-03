
import os

import mlflow
import mlflow.pyfunc
import pandas as pd

from mlflow.tracking import MlflowClient
from phishing_detection.features import extract_features


# Configuration MLflow
MLFLOW_TRACKING_URI = os.getenv(
    "MLFLOW_TRACKING_URI",
    "sqlite:///mlflow.db"
)

MODEL_NAME = "phishing-url-classifier"
MODEL_ALIAS = "champion"


def load_champion_model():
    """
    Charge le modèle associé à l'alias champion depuis MLflow.

    Retourne :
        model : modèle chargé
        version : numéro de version du modèle
    """

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)

    client = MlflowClient()

    # Récupérer la version associée à l'alias champion
    model_version = client.get_model_version_by_alias(
        name=MODEL_NAME,
        alias=MODEL_ALIAS
    )

    # Charger le modèle depuis MLflow
    model_uri = f"models:/{MODEL_NAME}@{MODEL_ALIAS}"
    model = mlflow.pyfunc.load_model(model_uri)

    return model, str(model_version.version)


def predict_url(url: str, model) -> int:
    """
    Extrait les features d'une URL et effectue la prédiction.
    """

    features = extract_features(url)

    prediction = model.predict(features)

    return int(prediction[0])
