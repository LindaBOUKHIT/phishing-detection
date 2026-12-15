"""Train, evaluate, and register the phishing classifier in MLflow."""

import argparse
import hashlib
import json
import os
from dataclasses import dataclass, field
from subprocess import CalledProcessError, check_output
from typing import Any

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.tracking import MlflowClient

from phishing_detection.config import load_config
from phishing_detection.data import get_s3_client, load_data_config
from phishing_detection.data.loader import get_dataset_hash, load_dataset
from phishing_detection.features import FEATURE_NAMES, FEATURE_VERSION, compute_features
from phishing_detection.training.train import SKOPS_TRUSTED_TYPES, evaluate, fit_with_test_set


@dataclass
class TrainingResult:
    """Résultat complet d'un entraînement (renvoyé par POST /train)."""

    version: str
    promoted: bool
    run_id: str
    alias: str
    metrics: dict[str, float]
    champion_f1: float | None = None
    comparison_status: str = "no_champion"
    thresholds: dict[str, float] = field(default_factory=dict)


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


def get_git_commit() -> str:
    """Commit du code : GIT_COMMIT (Docker), sinon git, sinon "unknown"."""
    commit = os.environ.get("GIT_COMMIT")
    if commit:
        return commit
    try:
        return check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, CalledProcessError):
        return "unknown"


def register(config: dict[str, Any], dataset_version: str = "v0") -> tuple[str, bool]:
    """Register a model version and update the champion alias if it qualifies."""
    result = train_and_register(config, dataset_version=dataset_version)
    return result.version, result.promoted


def train_and_register(
    config: dict[str, Any],
    dataset_version: str = "v0",
    tags: dict[str, str] | None = None,
) -> TrainingResult:
    """Cleaning, training et validation, puis enregistrement dans MLflow.

    Le modèle reçoit l'alias champion s'il passe les seuils de config.yaml et bat le
    champion actuel ; sinon il reçoit l'alias challenger et le modèle servi ne change pas.
    """
    data_config = load_data_config(dataset_version=dataset_version)
    s3_client = get_s3_client(data_config)
    dataset = load_dataset(s3_client, data_config)
    data_hash = get_dataset_hash(s3_client, data_config)
    model, x_test, y_test = fit_with_test_set(dataset, config)
    metrics = evaluate(model, x_test, y_test)

    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not tracking_uri:
        raise ValueError("Définir MLFLOW_TRACKING_URI pour enregistrer le modèle.")
    mlflow.set_tracking_uri(tracking_uri)
    tracking_config = config["mlflow"]
    mlflow.set_experiment(tracking_config["experiment"])
    name = tracking_config["registered_model"]
    alias = tracking_config["champion_alias"]
    challenger_alias = tracking_config["challenger_alias"]
    if alias == challenger_alias:
        raise ValueError("Les alias champion et challenger doivent être différents.")
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    commit = get_git_commit()
    example = pd.DataFrame([compute_features("https://example.com")], columns=FEATURE_NAMES)

    client = MlflowClient()
    champion_f1 = None
    status = "no_champion"
    if mlflow.search_registered_models(filter_string=f"name = '{name}'"):
        registered = client.get_registered_model(name)
        if alias in registered.aliases:
            champion_version = client.get_model_version_by_alias(name, alias).version
            champion = mlflow.sklearn.load_model(f"models:/{name}/{champion_version}")
            champion_columns = getattr(champion, "feature_names_in_", x_test.columns)
            if list(champion_columns) == list(x_test.columns):
                champion_metrics = evaluate(champion, x_test, y_test)
                champion_f1 = champion_metrics["f1"]
                status = "compared"
            else:
                status = "incompatible_champion_features"

    promoted = should_promote(metrics, config["threshold"], champion_f1)
    with mlflow.start_run() as run:
        mlflow.log_params(model.named_steps["classifier"].get_params())
        mlflow.log_param("test_size", config["data"]["test_size"])
        mlflow.log_metrics(metrics)
        if status == "compared":
            mlflow.log_metrics(
                {f"champion_{key}": value for key, value in champion_metrics.items()}
            )
            mlflow.set_tag("compared_champion_version", champion_version)
        mlflow.set_tags(
            {
                "data_hash": data_hash,
                "git_commit": commit,
                "config_hash": config_hash,
                "dataset_version": dataset_version,
                "feature_version": FEATURE_VERSION,
                **(tags or {}),
            }
        )
        # Copie de la config utilisée, visible dans les artefacts du run.
        mlflow.log_dict(config, "config.yaml")
        logged_model = mlflow.sklearn.log_model(
            model,
            name="model",
            input_example=example,
            pyfunc_predict_fn="predict_proba",
            skops_trusted_types=SKOPS_TRUSTED_TYPES,
        )
        version = mlflow.register_model(logged_model.model_uri, name)
        selected_alias = alias if promoted else challenger_alias
        client.set_registered_model_alias(name, selected_alias, version.version)
        mlflow.set_tag("comparison_status", status)
        mlflow.set_tag("promotion_decision", selected_alias)
    return TrainingResult(
        version=str(version.version),
        promoted=promoted,
        run_id=run.info.run_id,
        alias=selected_alias,
        metrics=metrics,
        champion_f1=champion_f1,
        comparison_status=status,
        thresholds=dict(config["threshold"]),
    )


def main() -> None:
    """Run the registration workflow from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-version", choices=("v0", "v1"), default="v0")
    args = parser.parse_args()
    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")
    config = load_config()
    version, promoted = register(config, dataset_version=args.dataset_version)
    name = config["mlflow"]["registered_model"]
    alias = config["mlflow"]["champion_alias"]
    challenger_alias = config["mlflow"]["challenger_alias"]
    status = f"alias @{alias} attribué" if promoted else f"alias @{challenger_alias} attribué"
    print(f"{name}, version {version} : {status}")


if __name__ == "__main__":
    main()
