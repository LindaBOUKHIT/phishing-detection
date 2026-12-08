"""Premier lancement de la plateforme (TICKET-68).

1. Si le dataset n'est pas dans S3 : le télécharger et l'envoyer.
2. S'il n'y a pas de modèle @champion dans MLflow : entraîner le premier modèle.

Relancé, il ne refait rien : tout existe déjà.
"""

import os

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from phishing_detection.config import load_config
from phishing_detection.data import (
    DataConfig,
    DataPipelineError,
    DatasetIntegrityError,
    S3Client,
    get_s3_client,
    load_data_config,
)
from phishing_detection.data.loader import get_dataset_hash
from phishing_detection.data.upload import upload_dataset
from phishing_detection.training.register import register


def dataset_exists(s3_client: S3Client, data_config: DataConfig) -> bool:
    """Le dataset est présent si son empreinte SHA-256 est lisible dans S3."""
    try:
        get_dataset_hash(s3_client=s3_client, config=data_config)
    except (DataPipelineError, DatasetIntegrityError):
        return False
    return True


def champion_exists(config: dict) -> bool:
    """Vrai si le modèle a déjà une version avec l'alias @champion."""
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    try:
        MlflowClient().get_model_version_by_alias(
            config["mlflow"]["registered_model"], config["mlflow"]["champion_alias"]
        )
    except MlflowException:
        return False
    return True


def main() -> None:
    config = load_config()
    data_config = load_data_config()
    s3_client = get_s3_client(data_config)

    if dataset_exists(s3_client, data_config):
        print("Dataset déjà présent dans S3.")
    else:
        print("Dataset absent de S3 : téléchargement et envoi.")
        upload_dataset(s3_client=s3_client, config=data_config, progress=print)

    if champion_exists(config):
        print("Modèle @champion déjà présent : pas d'entraînement.")
    else:
        print("Pas de modèle @champion : entraînement du premier modèle.")
        version, promoted = register(config)
        print(f"Version {version} enregistrée, champion : {promoted}")


if __name__ == "__main__":
    main()
