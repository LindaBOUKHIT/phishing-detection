import os

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.exceptions import MlflowException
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
# 2. ERREURS DU CHARGEMENT
# ==========================================


class ModelLoadingError(RuntimeError):
    """Erreur générale de chargement du modèle."""


class MLflowUnavailableError(ModelLoadingError):
    """MLflow est indisponible ou inaccessible."""


class ChampionNotFoundError(ModelLoadingError):
    """Aucun modèle champion disponible."""


# ==========================================
# 3. CHARGEMENT DU MODÈLE CHAMPION
# ==========================================


def get_champion_version() -> str:
    """Récupère la version actuelle du modèle champion."""

    tracking_uri = os.getenv("MLFLOW_TRACKING_URI")

    if not tracking_uri:
        raise MLflowUnavailableError(
            "MLFLOW_TRACKING_URI non configurée"
        )

    try:
        mlflow.set_tracking_uri(tracking_uri)

        client = MlflowClient()

        model_version = client.get_model_version_by_alias(
            name=MODEL_NAME,
            alias=MODEL_ALIAS,
        )

        return str(model_version.version)

    except MlflowException as error:
        error_code = error.error_code
        message = str(error).lower()

        if (
            error_code == "RESOURCE_DOES_NOT_EXIST"
            or (
                error_code == "INVALID_PARAMETER_VALUE"
                and "alias" in message
                and "not found" in message
            )
        ):
            raise ChampionNotFoundError(
                f"Aucun modèle @{MODEL_ALIAS} disponible"
            ) from error

        raise MLflowUnavailableError(
            "Impossible d'interroger le registre MLflow"
        ) from error

    except Exception as error:
        raise MLflowUnavailableError(
            "Impossible de communiquer avec MLflow"
        ) from error


def load_model_version(version: str):
    """Charge une version précise du modèle depuis MLflow."""

    model_uri = f"models:/{MODEL_NAME}/{version}"

    try:
        return mlflow.sklearn.load_model(model_uri)

    except Exception as error:
        raise ModelLoadingError(
            f"Impossible de charger le modèle version {version}"
        ) from error


def load_champion_model():
    """Charge le modèle champion depuis MLflow."""

    version = get_champion_version()

    model = load_model_version(version)

    return model, version


# ==========================================
# 4. PRÉDICTION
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

    label = "phishing" if proba_phishing >= PHISHING_THRESHOLD else "legitimate"

    return {
        "label": label,
        "proba_phishing": proba_phishing,
        "features": features,  # enregistrées dans la table predictions (TICKET-47)
    }