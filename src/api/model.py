
import os

import mlflow
import mlflow.sklearn
from mlflow.tracking import MlflowClient

from phishing_detection.features import extract_features


MLFLOW_TRACKING_URI = os.getenv(
    "MLFLOW_TRACKING_URI",
    "sqlite:///mlflow.db"
)

MODEL_NAME = "phishing-url-classifier"
MODEL_ALIAS = "champion"


def load_champion_model():
    """Charge le modèle champion depuis MLflow."""

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)

    client = MlflowClient()

    model_version = client.get_model_version_by_alias(
        name=MODEL_NAME,
        alias=MODEL_ALIAS
    )

    model_uri = f"models:/{MODEL_NAME}@{MODEL_ALIAS}"

    model = mlflow.sklearn.load_model(model_uri)

    return model, str(model_version.version)


def predict_url(url: str, model):
    """Extrait les features et prédit la classe et sa probabilité."""

    features = extract_features(url)

    prediction = int(model.predict(features)[0])

    # Dans le dataset : 0 = phishing, 1 = légitime
    label = "phishing" if prediction == 0 else "legitimate"

    probabilities = model.predict_proba(features)[0]

    # On récupère la probabilité de la classe phishing (0)
    phishing_index = list(model.classes_).index(0)
    proba = float(probabilities[phishing_index])

    return {
        "label": label,
        "proba": proba
    }
