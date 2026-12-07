
import os

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.tracking import MlflowClient

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES, compute_features


# ==========================================
# 1. CONFIGURATION
# ==========================================

config = load_config()

MODEL_NAME = config["mlflow"]["registered_model"]
MODEL_ALIAS = config["mlflow"]["champion_alias"]
PHISHING_THRESHOLD = config["inference"]["phishing_threshold"]


# ==========================================
# 2. CHARGEMENT DU MODÈLE CHAMPION
# ==========================================

def load_champion_model():
    """Charge le modèle champion depuis MLflow."""

    tracking_uri = os.getenv("MLFLOW_TRACKING_URI")

    if not tracking_uri:
        raise RuntimeError("MLFLOW_TRACKING_URI non configurée")

    mlflow.set_tracking_uri(tracking_uri)

    client = MlflowClient()

    model_version = client.get_model_version_by_alias(
        name=MODEL_NAME,
        alias=MODEL_ALIAS,
    )

    model_uri = f"models:/{MODEL_NAME}/{model_version.version}"

    model = mlflow.sklearn.load_model(model_uri)

    return model, str(model_version.version)


# ==========================================
# 3. PRÉDICTION
# ==========================================

def predict_url(url: str, model):
    """Calcule la probabilité de phishing d'une URL."""

    features = compute_features(url)

    features_df = pd.DataFrame(
        [features],
        columns=FEATURE_NAMES,
    )

    probabilities = model.predict_proba(features_df)[0]

    phishing_index = list(model.classes_).index(0)

    proba_phishing = float(probabilities[phishing_index])

    label = (
        "phishing"
        if proba_phishing >= PHISHING_THRESHOLD
        else "legitimate"
    )

    return {
        "label": label,
        "proba_phishing": proba_phishing,
        "features": features,  # enregistrées dans la table predictions (TICKET-47)
    }
