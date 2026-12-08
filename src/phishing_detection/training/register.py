"""Train, evaluate, and register the phishing classifier in MLflow."""

import hashlib
import json
import os
import subprocess
from typing import Any

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.tracking import MlflowClient

from phishing_detection.config import load_config
from phishing_detection.data import get_s3_client, load_data_config
from phishing_detection.data.loader import get_dataset_hash, load_dataset
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.training.train import train


def should_promote(
    metrics: dict[str, float],
    thresholds: dict[str, float],
    champion_f1: float | None,
) -> bool:
    """Apply the C3 thresholds and compare F1 for the phishing class."""
    return (
        metrics["accuracy"] >= thresholds["min_accuracy"]
        and metrics["f1"] >= thresholds["min_f1"]
        and (champion_f1 is None or metrics["f1"] > champion_f1)
    )


def register(config: dict[str, Any]) -> tuple[str, bool]:
    """Register a model version and update the champion alias if it qualifies."""
    data_config = load_data_config()
    s3_client = get_s3_client(data_config)
    dataset = load_dataset(s3_client, data_config)
    data_hash = get_dataset_hash(s3_client, data_config)
    model, metrics = train(dataset, config)

    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not tracking_uri:
        raise ValueError("Définir MLFLOW_TRACKING_URI pour enregistrer le modèle.")
    mlflow.set_tracking_uri(tracking_uri)
    tracking_config = config["mlflow"]
    mlflow.set_experiment(tracking_config["experiment"])
    name = tracking_config["registered_model"]
    alias = tracking_config["champion_alias"]
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    example = pd.DataFrame([compute_features("https://example.com")], columns=FEATURE_NAMES)

    with mlflow.start_run():
        mlflow.log_params(model.named_steps["classifier"].get_params())
        mlflow.log_param("test_size", config["data"]["test_size"])
        mlflow.log_metrics(metrics)
        mlflow.set_tags(
            {
                "data_hash": data_hash,
                "git_commit": commit,
                "config_hash": config_hash,
                "feature_version": "v0",
            }
        )
        logged_model = mlflow.sklearn.log_model(
            model, name="model", input_example=example, pyfunc_predict_fn="predict_proba"
        )
        version = mlflow.register_model(logged_model.model_uri, name)

    client = MlflowClient()
    champion_f1 = None
    if alias in client.get_registered_model(name).aliases:
        champion = client.get_model_version_by_alias(name, alias)
        champion_f1 = client.get_run(champion.run_id).data.metrics["f1"]

    promoted = should_promote(metrics, config["threshold"], champion_f1)
    if promoted:
        client.set_registered_model_alias(name, alias, version.version)
    return str(version.version), promoted


def main() -> None:
    """Run the registration workflow from the command line."""
    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")
    config = load_config()
    version, promoted = register(config)
    name = config["mlflow"]["registered_model"]
    alias = config["mlflow"]["champion_alias"]
    status = f"alias @{alias} attribué" if promoted else f"alias @{alias} conservé"
    print(f"{name}, version {version} : {status}")


if __name__ == "__main__":
    main()
