"""Premier lancement de la plateforme (TICKET-68).

1. Si le dataset PhiUSIIL (v0) n'est pas dans S3 : le télécharger depuis UCI et l'envoyer.
2. Si le dataset enrichi (v1) n'est pas dans S3 : le télécharger depuis la Release GitHub,
   vérifier son SHA-256 et l'envoyer.
3. S'il n'y a pas de modèle @champion dans MLflow : entraîner le premier modèle
   (sur TRAINING_DATASET_VERSION).

Relancé, il ne refait rien : tout existe déjà.
"""

import os
from collections.abc import Callable
from urllib.request import urlopen

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from phishing_detection.config import load_config
from phishing_detection.data import (
    DataConfig,
    DataPipelineError,
    DatasetDownloadError,
    DatasetIntegrityError,
    S3Client,
    get_s3_client,
    load_data_config,
    sha256_bytes,
)
from phishing_detection.data.loader import get_dataset_hash
from phishing_detection.data.rebuild_v1 import RELEASE_SHA256
from phishing_detection.data.upload import upload_csv_payload, upload_dataset
from phishing_detection.training.register import register

RELEASE_URL = (
    "https://github.com/LindaBOUKHIT/phishing-detection/releases/download/"
    "dataset-v1.1.0/partitions.csv.gz"
)
DOWNLOAD_TIMEOUT = 300
# Le serveur UCI peut être très lent (mesuré à 12 Ko/s le 11/12) : 60 s ne suffisent pas.
UCI_DOWNLOAD_TIMEOUT = 900
# Dataset du premier modèle (et du réentraînement automatique, TICKET-77). Depuis le
# TICKET-94 : v1 (4 sources), avec le gradient boosting de config.yaml et les features v2.
# Validation v1 : accuracy 0.870, F1 0.825, au-dessus des seuils (0.80 / 0.75).
TRAINING_DATASET_VERSION = "v1"


def dataset_exists(s3_client: S3Client, data_config: DataConfig) -> bool:
    """Le dataset est présent si son empreinte SHA-256 est lisible dans S3."""
    try:
        get_dataset_hash(s3_client=s3_client, config=data_config)
    except (DataPipelineError, DatasetIntegrityError):
        return False
    return True


def download_release(
    url: str = RELEASE_URL,
    expected_sha256: str = RELEASE_SHA256,
    opener: Callable[..., object] = urlopen,
) -> bytes:
    """Télécharge le dataset v1 de la Release GitHub et vérifie son empreinte."""
    try:
        with opener(url, timeout=DOWNLOAD_TIMEOUT) as response:
            payload = response.read()
    except OSError as exc:
        raise DatasetDownloadError(f"Téléchargement de la Release impossible : {url}") from exc
    digest = sha256_bytes(payload)
    if digest != expected_sha256:
        raise DatasetIntegrityError(
            f"SHA-256 de la Release inattendu : {digest} (attendu {expected_sha256})"
        )
    return payload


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
        print("Dataset v0 (PhiUSIIL) déjà présent dans S3.")
    else:
        print("Dataset v0 (PhiUSIIL) absent de S3 : téléchargement et envoi.")
        upload_dataset(
            s3_client=s3_client,
            config=data_config,
            timeout=UCI_DOWNLOAD_TIMEOUT,
            progress=print,
        )

    data_config_v1 = load_data_config(dataset_version="v1")
    if dataset_exists(s3_client, data_config_v1):
        print("Dataset v1 (enrichi) déjà présent dans S3.")
    else:
        print("Dataset v1 (enrichi) absent de S3 : téléchargement depuis la Release GitHub.")
        upload_csv_payload(
            download_release(), s3_client=s3_client, config=data_config_v1, progress=print
        )

    if champion_exists(config):
        print("Modèle @champion déjà présent : pas d'entraînement.")
    else:
        print(f"Pas de modèle @champion : entraînement sur le dataset {TRAINING_DATASET_VERSION}.")
        version, promoted = register(config, dataset_version=TRAINING_DATASET_VERSION)
        print(f"Version {version} enregistrée, champion : {promoted}")


if __name__ == "__main__":
    main()
