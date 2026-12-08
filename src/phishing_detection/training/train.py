"""Train and evaluate the initial URL classifier."""

import argparse
from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from phishing_detection.config import load_config
from phishing_detection.data import DataConfig
from phishing_detection.data.cleaning import clean_dataset
from phishing_detection.data.loader import load_dataset
from phishing_detection.data.validation import DataValidator
from phishing_detection.features import FEATURE_NAMES, compute_features

PHISHING_LABEL = 0


def train(dataset: pd.DataFrame, config: dict[str, Any]) -> tuple[Pipeline, dict[str, float]]:
    """Fit on the training split and score phishing detection on held-out URLs."""
    model, x_test, y_test = fit_with_test_set(dataset, config)
    return model, evaluate(model, x_test, y_test)


def fit_with_test_set(
    dataset: pd.DataFrame, config: dict[str, Any]
) -> tuple[Pipeline, pd.DataFrame, pd.Series]:
    """Fit the pipeline and return the exact holdout used for model comparisons."""
    # Validation du dataset
    validator = DataValidator(DataConfig.from_mapping(config))
    validator.validate(dataset)

    # Nettoyage du dataset
    dataset = clean_dataset(dataset, config)

    data_config = config["data"]
    labels = dataset[data_config["target"]]
    if labels.isna().any() or set(labels.unique()) != {0, 1}:
        raise ValueError("Le CSV doit contenir les deux labels (0 = phishing, 1 = légitime).")

    features = pd.DataFrame(
        [compute_features(url) for url in dataset["URL"]], columns=FEATURE_NAMES
    )
    x_train, x_test, y_train, y_test = train_test_split(
        features,
        labels,
        test_size=data_config["test_size"],
        random_state=data_config["random_state"],
        stratify=labels,
    )
    params = {"random_state": data_config["random_state"], **config["model"]["params"]}

    # Pipeline de preprocessing et d'entraînement
    model = Pipeline(
        [
            ("preprocessor", StandardScaler()),
            ("classifier", LogisticRegression(**params)),
        ]
    )

    model.fit(x_train, y_train)
    return model, x_test, y_test


def evaluate(model: Pipeline, x_test: pd.DataFrame, y_test: pd.Series) -> dict[str, float]:
    """Compute test metrics with phishing as the positive class."""
    predictions = model.predict(x_test)
    return {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "f1": float(f1_score(y_test, predictions, pos_label=PHISHING_LABEL, zero_division=0)),
        "precision": float(
            precision_score(y_test, predictions, pos_label=PHISHING_LABEL, zero_division=0)
        ),
        "recall": float(
            recall_score(y_test, predictions, pos_label=PHISHING_LABEL, zero_division=0)
        ),
    }


def main() -> None:
    """Run training against S3 or an explicitly supplied local CSV."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="CSV local de développement")
    args = parser.parse_args()
    config = load_config()
    dataset = load_dataset() if args.csv is None else pd.read_csv(args.csv)
    _, metrics = train(dataset, config)
    for name, value in metrics.items():
        print(f"{name}: {value:.4f}")


if __name__ == "__main__":
    main()
