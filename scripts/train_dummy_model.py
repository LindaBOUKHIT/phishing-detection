
import pandas as pd
import mlflow
import mlflow.sklearn

from pathlib import Path
from sklearn.dummy import DummyClassifier
from mlflow.tracking import MlflowClient

from phishing_detection.features import extract_features


# Configuration
ROOT_DIR = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT_DIR / "data" / "raw" / "PhiUSIIL_Phishing_URL_Dataset.csv"

MLFLOW_TRACKING_URI = "sqlite:///mlflow.db"
EXPERIMENT_NAME = "phishing-detection"
MODEL_NAME = "phishing-url-classifier"
MODEL_ALIAS = "champion"

SAMPLE_SIZE = 20_000


def main():
    # 1. Configurer MLflow
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT_NAME)

    # 2. Charger le dataset
    print("Chargement du dataset...")
    df = pd.read_csv(DATASET_PATH)

    df = df[["URL", "label"]].dropna()

    # Échantillon aléatoire pour ce modèle temporaire
    sample = df.sample(
        n=min(SAMPLE_SIZE, len(df)),
        random_state=42
    )

    print(f"Nombre d'URLs utilisées : {len(sample)}")

    # 3. Extraire les caractéristiques des URLs
    print("Extraction des features...")

    X = pd.DataFrame([
        extract_features(url).iloc[0].to_dict()
        for url in sample["URL"]
    ])

    y = sample["label"].astype(int)

    # 4. Entraîner le DummyClassifier
    print("Entraînement du modèle...")

    model = DummyClassifier(strategy="most_frequent")
    model.fit(X, y)

    # 5. Enregistrer le modèle dans MLflow
    print("Enregistrement dans MLflow...")

    with mlflow.start_run() as run:
        mlflow.log_param("model_type", "DummyClassifier")
        mlflow.log_param("strategy", "most_frequent")
        mlflow.log_param("sample_size", len(sample))
        mlflow.log_param("feature_count", X.shape[1])

        mlflow.sklearn.log_model(
            sk_model=model,
            artifact_path="model"
        )

        model_uri = f"runs:/{run.info.run_id}/model"

        # Enregistrer le modèle dans le Model Registry
        model_version = mlflow.register_model(
            model_uri=model_uri,
            name=MODEL_NAME
        )

    # 6. Attribuer l'alias champion
    client = MlflowClient()

    client.set_registered_model_alias(
        name=MODEL_NAME,
        alias=MODEL_ALIAS,
        version=model_version.version
    )

    print("\nModèle enregistré avec succès !")
    print(f"Nom : {MODEL_NAME}")
    print(f"Version : {model_version.version}")
    print(f"Alias : {MODEL_ALIAS}")
    print(f"URI : models:/{MODEL_NAME}@{MODEL_ALIAS}")


if __name__ == "__main__":
    main()
