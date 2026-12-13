"""Train and evaluate the initial URL classifier."""

import argparse
from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.base import ClassifierMixin
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from phishing_detection.config import load_config
from phishing_detection.data import DataConfig, DatasetValidationError, load_data_config
from phishing_detection.data.cleaning import clean_dataset
from phishing_detection.data.loader import load_dataset, parse_csv_payload
from phishing_detection.data.validation import DataValidator
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.inference.explain import attach_reference

PHISHING_LABEL = 0

# Modèles utilisables via `model.name` dans config.yaml (TICKET-58). Le choix vient de la
# comparaison des notebooks (TICKET-56) : hist_gradient_boosting. N'ajouter un modèle ici
# qu'avec ses types skops dans SKOPS_TRUSTED_TYPES : sinon MLflow ne peut pas le recharger
# (test_chaque_modele_propose_se_recharge_depuis_mlflow).
CLASSIFIERS: dict[str, type[ClassifierMixin]] = {
    "logistic_regression": LogisticRegression,
    "hist_gradient_boosting": HistGradientBoostingClassifier,
}

# Types que skops (format de sauvegarde MLflow des modèles sklearn) refuse par défaut et
# qu'il faut déclarer de confiance à l'enregistrement : les arbres du gradient boosting.
SKOPS_TRUSTED_TYPES = ["sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"]


def build_classifier(model_config: dict[str, Any], random_state: int) -> ClassifierMixin:
    """Instancie le classifieur nommé dans config.yaml avec ses paramètres."""
    name = model_config["name"]
    if name not in CLASSIFIERS:
        known = ", ".join(sorted(CLASSIFIERS))
        raise ValueError(f"Modèle inconnu dans config.yaml : {name!r} (attendu : {known})")
    params = {"random_state": random_state, **(model_config.get("params") or {})}
    return CLASSIFIERS[name](**params)


def train(dataset: pd.DataFrame, config: dict[str, Any]) -> tuple[Pipeline, dict[str, float]]:
    """Fit the pipeline and evaluate the designated holdout."""
    model, x_holdout, y_holdout = fit_with_test_set(dataset, config)
    return model, evaluate(model, x_holdout, y_holdout)


def fit_with_test_set(
    dataset: pd.DataFrame, config: dict[str, Any]
) -> tuple[Pipeline, pd.DataFrame, pd.Series]:
    """Return validation for v1 and the random holdout for v0."""

    # Generic structural validation also supports small local fixtures.
    # The versioned loader enforces the full frozen dataset contract.
    DataValidator(DataConfig.from_mapping(config)).validate(dataset)
    data_config = config["data"]
    target = data_config["target"]

    def matrix(rows: pd.DataFrame) -> pd.DataFrame:
        return pd.DataFrame([compute_features(url) for url in rows["URL"]], columns=FEATURE_NAMES)

    partition_columns = {"source", "group", "split"}
    if partition_columns.intersection(dataset.columns):
        if not partition_columns.issubset(dataset.columns):
            raise DatasetValidationError("Colonnes source/group/split obligatoires")
        for column in sorted(partition_columns):
            values = dataset[column]
            if (
                values.isna().any()
                or pd.api.types.infer_dtype(values, skipna=True) != "string"
                or values.str.strip().eq("").any()
            ):
                raise DatasetValidationError(f"Colonne {column}: valeurs invalides")
        if not dataset["URL"].is_unique:
            raise DatasetValidationError("URL dupliquées dans le dataset partitionné")
        if set(dataset["split"]) != {"train", "validation", "test"}:
            raise DatasetValidationError("Partitions invalides")
        if dataset.groupby("group")["split"].nunique().gt(1).any():
            raise DatasetValidationError("Fuite de groupes entre partitions")
        if dataset.groupby("split")[target].nunique().ne(2).any():
            raise DatasetValidationError("Chaque partition doit contenir les deux labels")

        # Never change held-out membership or fit on validation/test rows.
        train_rows = clean_dataset(dataset.loc[dataset["split"].eq("train")], config)
        validation_rows = dataset.loc[dataset["split"].eq("validation")]
        if set(train_rows[target]) != {0, 1}:
            raise DatasetValidationError("Train doit contenir les deux labels après nettoyage")
        x_train, x_test = matrix(train_rows), matrix(validation_rows)
        y_train, y_test = train_rows[target], validation_rows[target]
    else:
        dataset = clean_dataset(dataset, config)
        labels = dataset[target]
        if set(labels) != {0, 1}:
            raise DatasetValidationError("Le CSV doit contenir les deux labels (0 et 1)")
        x_train, x_test, y_train, y_test = train_test_split(
            matrix(dataset),
            labels,
            test_size=data_config["test_size"],
            random_state=data_config["random_state"],
            stratify=labels,
        )
    # Le StandardScaler est sans effet sur les arbres mais garde une seule forme de pipeline
    # (explications, monitoring et tests lisent `preprocessor` et `classifier`).
    model = Pipeline(
        [
            ("preprocessor", StandardScaler()),
            ("classifier", build_classifier(config["model"], data_config["random_state"])),
        ]
    )

    model.fit(x_train, y_train)
    # URL « type » du train, gardée dans le modèle : sert aux explications de /predict.
    attach_reference(model, x_train)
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
