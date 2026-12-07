"""Train and evaluate the initial URL classifier."""

import argparse
from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from phishing_detection.config import load_config
from phishing_detection.data import load_data_config
from phishing_detection.data.loader import load_dataset, parse_csv_payload
from phishing_detection.features import FEATURE_NAMES, compute_features

PHISHING_LABEL = 0


def train(dataset: pd.DataFrame, config: dict[str, Any]) -> tuple[Pipeline, dict[str, float]]:
    """Fit on the training split and score phishing detection on held-out URLs."""
    data_config = config["data"]
    labels = dataset[data_config["target"]]
    if labels.isna().any() or set(labels.unique()) != {0, 1}:
        raise ValueError("Le CSV doit contenir les deux labels (0 = phishing, 1 = légitime).")

    def matrix(rows: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame([compute_features(url) for url in rows["URL"]], columns=FEATURE_NAMES)

    if {"group", "source"}.intersection(dataset.columns) and "split" not in dataset.columns:
        raise ValueError("Partition split manquante pour un dataset enrichi")
    if "split" in dataset.columns:
        if not {"group", "source"}.issubset(dataset.columns):
            raise ValueError("Le dataset partitionné doit fournir group et source")
        if not dataset["URL"].is_unique:
            raise ValueError("URL dupliquées dans le dataset partitionné")
        if set(dataset["split"]) != {"train", "validation", "test"}:
            raise ValueError("Partitions invalides")
        if dataset["group"].isna().any() or dataset.groupby("group")["split"].nunique().gt(1).any():
            raise ValueError("Fuite de groupes entre partitions")
        train_rows = dataset.loc[dataset["split"].eq("train")]
        validation_rows = dataset.loc[dataset["split"].eq("validation")]
        if any(
            set(rows[data_config["target"]]) != {0, 1} for rows in (train_rows, validation_rows)
        ):
            raise ValueError("Train et validation doivent contenir les deux labels")

        x_train, x_test = matrix(train_rows), matrix(validation_rows)
        y_train, y_test = train_rows[data_config["target"]], validation_rows[data_config["target"]]
    else:
        features = matrix(dataset)
        x_train, x_test, y_train, y_test = train_test_split(
            features,
            labels,
            test_size=data_config["test_size"],
            random_state=data_config["random_state"],
            stratify=labels,
        )
    params = {"random_state": data_config["random_state"], **config["model"]["params"]}
    model = Pipeline([("classifier", LogisticRegression(**params))])
    model.fit(x_train, y_train)
    predictions = model.predict(x_test)
    metrics = {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "f1": float(f1_score(y_test, predictions, pos_label=PHISHING_LABEL, zero_division=0)),
        "precision": float(
            precision_score(y_test, predictions, pos_label=PHISHING_LABEL, zero_division=0)
        ),
        "recall": float(
            recall_score(y_test, predictions, pos_label=PHISHING_LABEL, zero_division=0)
        ),
    }
    return model, metrics


def main() -> None:
    """Run training against S3 or an explicitly supplied local CSV."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="CSV local de développement")
    parser.add_argument("--dataset-version", choices=("v0", "v1"), default="v0")
    args = parser.parse_args()
    config = load_config()
    data_settings = load_data_config(dataset_version=args.dataset_version)
    if args.csv is None:
        dataset = load_dataset(config=data_settings)
    elif args.dataset_version == "v1":
        dataset = parse_csv_payload(args.csv.read_bytes(), data_settings)
    else:
        dataset = pd.read_csv(args.csv)
    _, metrics = train(dataset, config)
    if "split" in dataset.columns:
        print("Métriques validation (test réservé non évalué)")
    for name, value in metrics.items():
        print(f"{name}: {value:.4f}")


if __name__ == "__main__":
    main()
