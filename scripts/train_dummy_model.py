
import os
from pathlib import Path

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.tracking import MlflowClient
from sklearn.dummy import DummyClassifier

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES, compute_features


# ==========================================
# 1. CONFIGURATION
# ==========================================

ROOT_DIR = Path(__file__).resolve().parents[1]

config = load_config()

DATASET_PATH = ROOT_DIR / "data" / config["data"]["raw_key"]

EXPERIMENT_NAME = config["mlflow"]["experiment"]
MODEL_NAME = config["mlflow"]["registered_model"]
MODEL_ALIAS = config["mlflow"]["champion_alias"]

TARGET_COLUMN = config["data"]["target"]
RANDOM_STATE = config["data"]["random_state"]

SAMPLE_SIZE = 20_000


# ==========================================
# 2. ENTRAÎNEMENT ET ENREGISTREMENT
# ==========================================

def main():

    # Configuration MLflow
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI")

    if not tracking_uri:
        raise RuntimeError("MLFLOW_TRACKING_URI non configurée")

    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(EXPERIMENT_NAME)

    # Chargement du dataset
    print("Chargement du dataset...")

    df = pd.read_csv(DATASET_PATH)

    df = df[["URL", TARGET_COLUMN]].dropna()

    sample = df.sample(
        n=min(SAMPLE_SIZE, len(df)),
        random_state=RANDOM_STATE,
    )

    print(f"Nombre d'URLs utilisées : {len(sample)}")

    # Extraction des features de Nassim
    print("Extraction des features...")

    X = pd.DataFrame(
        [compute_features(url) for url in sample["URL"]],
        columns=FEATURE_NAMES,
    )

    y = sample[TARGET_COLUMN].astype(int)

    print(f"Features utilisées : {FEATURE_NAMES}")

    # Entraînement du DummyClassifier
    print("Entraînement du modèle...")

    model = DummyClassifier(strategy="most_frequent")
    model.fit(X, y)

    # Enregistrement dans MLflow
    print("Enregistrement dans MLflow...")

    with mlflow.start_run():

        mlflow.log_param("model_type", "DummyClassifier")
        mlflow.log_param("strategy", "most_frequent")
        mlflow.log_param("sample_size", len(sample))
        mlflow.log_param("feature_count", X.shape[1])
        mlflow.log_param("random_state", RANDOM_STATE)

        signature = mlflow.models.infer_signature(
            X,
            model.predict(X),
        )

        model_info = mlflow.sklearn.log_model(
            sk_model=model,
            name="model",
            signature=signature,
            input_example=X.head(5),
        )

        model_version = mlflow.register_model(
            model_uri=model_info.model_uri,
            name=MODEL_NAME,
        )

    # Attribution de l'alias champion
    client = MlflowClient()

    client.set_registered_model_alias(
        name=MODEL_NAME,
        alias=MODEL_ALIAS,
        version=model_version.version,
    )

    print("\nModèle enregistré avec succès !")
    print(f"Nom : {MODEL_NAME}")
    print(f"Version : {model_version.version}")
    print(f"Alias : {MODEL_ALIAS}")
    print(f"URI : models:/{MODEL_NAME}@{MODEL_ALIAS}")


if __name__ == "__main__":
    main()
