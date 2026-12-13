import logging
import os

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES, FEATURE_VERSION, compute_features

# ==========================================
# 1. CONFIGURATION
# ==========================================

logger = logging.getLogger(__name__)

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


class IncompatibleModelError(ModelLoadingError):
    """Le modèle a été entraîné sur d'autres features que celles calculées par l'API."""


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
        model = mlflow.sklearn.load_model(model_uri)

    except Exception as error:
        raise ModelLoadingError(
            f"Impossible de charger le modèle version {version}"
        ) from error

    # Au démarrage comme au rechargement : un champion incompatible n'est jamais servi.
    check_feature_compatibility(model)
    check_feature_version(get_model_feature_version(version))

    return model


def check_feature_compatibility(model) -> None:
    """Refuse un modèle entraîné sur d'autres colonnes que celles calculées par l'API.

    Politique :

    - le modèle connaît ses colonnes (``feature_names_in_``, cas de train.py qui entraîne sur un
      DataFrame) : elles doivent être exactement ``FEATURE_NAMES``, dans le même ordre ;
    - il ne connaît que leur nombre (``n_features_in_``, entraîné sur un tableau NumPy) : ce
      nombre doit être celui de l'API. On ne peut pas vérifier lesquelles : avertissement ;
    - il ne dit rien de ses colonnes : accepté avec un avertissement.

    Le contrôle des noms ne voit pas un changement de calcul à noms égaux : c'est le rôle du
    tag ``feature_version`` (:func:`check_feature_version`).
    """
    expected = getattr(model, "feature_names_in_", None)
    if isinstance(expected, np.ndarray):
        names = [str(name) for name in expected]
        if names == FEATURE_NAMES:
            return
        if sorted(names) == sorted(FEATURE_NAMES):
            raise IncompatibleModelError(
                "Le modèle @champion utilise les features de l'API dans un autre ordre "
                f"(version {FEATURE_VERSION}). Ordre du modèle : {names} ; ordre de l'API : "
                f"{FEATURE_NAMES}. Réentraîner le modèle."
            )
        missing = sorted(set(names) - set(FEATURE_NAMES))
        extra = sorted(set(FEATURE_NAMES) - set(names))
        raise IncompatibleModelError(
            "Le modèle @champion n'utilise pas les features de l'API "
            f"(version {FEATURE_VERSION}). Absentes de l'API : {missing or 'aucune'} ; "
            f"inconnues du modèle : {extra or 'aucune'}. Réentraîner le modèle."
        )

    count = getattr(model, "n_features_in_", None)
    if isinstance(count, (int, np.integer)) and not isinstance(count, bool):
        if count != len(FEATURE_NAMES):
            raise IncompatibleModelError(
                f"Le modèle @champion a été entraîné sur {count} features, l'API en calcule "
                f"{len(FEATURE_NAMES)} (version {FEATURE_VERSION}). Réentraîner le modèle."
            )
        logger.warning(
            "Modèle sans noms de colonnes : seul leur nombre (%d) a pu être vérifié", count
        )
        return

    logger.warning("Le modèle ne dit rien de ses colonnes : compatibilité non vérifiée")


def get_model_feature_version(version: str) -> str | None:
    """Tag ``feature_version`` du run qui a produit cette version du modèle (``None`` si absent)."""
    try:
        client = MlflowClient()
        run_id = client.get_model_version(name=MODEL_NAME, version=version).run_id
        tags = client.get_run(run_id).data.tags
    except Exception as error:
        raise MLflowUnavailableError(
            f"Impossible de lire les tags du modèle version {version}"
        ) from error
    value = tags.get("feature_version") if isinstance(tags, dict) else None
    return value if isinstance(value, str) else None


def check_feature_version(model_feature_version: str | None) -> None:
    """Refuse un modèle dont les features ont été calculées par une autre version de features.py.

    À noms de colonnes égaux, le calcul a pu changer (ex. TICKET-93) : seul ce tag le dit.
    Un modèle sans tag (enregistré hors de register.py) est accepté avec un avertissement.
    """
    if model_feature_version is None:
        logger.warning("Modèle sans tag feature_version : version des features non vérifiée")
        return
    if model_feature_version != FEATURE_VERSION:
        raise IncompatibleModelError(
            f"Le modèle @champion a été entraîné avec les features {model_feature_version}, "
            f"l'API calcule les features {FEATURE_VERSION}. Réentraîner le modèle."
        )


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