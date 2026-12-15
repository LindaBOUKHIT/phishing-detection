import hashlib
import json
import os
import subprocess
from pathlib import Path

import joblib
import mlflow
import mlflow.sklearn

from phishing_detection.config import load_config
from phishing_detection.data import load_data_config
from phishing_detection.data.loader import parse_csv_payload
from phishing_detection.features import FEATURE_NAMES, FEATURE_VERSION
from phishing_detection.training.train import (
    SKOPS_TRUSTED_TYPES,
    evaluate,
    fit_with_test_set,
)

path = Path(os.environ["PHISHING_DATASET_PATH"])
payload = path.read_bytes()
sha = hashlib.sha256(payload).hexdigest()

assert sha == "41683bbdac48fe7c131a42d73fdc7272c75c82cb51bc7566180945a8532b3eae"
assert FEATURE_VERSION == "v2"
assert len(FEATURE_NAMES) == 12
assert "is_https" not in FEATURE_NAMES

config = load_config()
dataset = parse_csv_payload(payload, load_data_config(dataset_version="v1"))

print("Dataset :", len(dataset))
print(dataset["split"].value_counts())

model, x_val, y_val = fit_with_test_set(dataset, config)
metrics = evaluate(model, x_val, y_val)

mlflow.set_tracking_uri("http://localhost:5000")
mlflow.set_experiment("ticket79-real-urls")

with mlflow.start_run(run_name="hgb_v2_reference") as run:
    mlflow.log_params(model.named_steps["classifier"].get_params())
    mlflow.log_metrics(metrics)

    mlflow.set_tags(
        {
            "feature_version": FEATURE_VERSION,
            "dataset_version": "v1",
            "data_hash": sha,
            "evaluation_split": "validation",
            "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        }
    )

    mlflow.log_dict(config, "config.yaml")

    logged = mlflow.sklearn.log_model(
        model,
        name="model",
        input_example=x_val.head(1),
        pyfunc_predict_fn="predict_proba",
        skops_trusted_types=SKOPS_TRUSTED_TYPES,
    )

    output = Path("data/ticket79")
    output.mkdir(parents=True, exist_ok=True)

    joblib.dump(model, output / "hgb_v2.joblib")

    metadata = {
        "run_id": run.info.run_id,
        "model_uri": logged.model_uri,
        "feature_version": FEATURE_VERSION,
        "feature_names": FEATURE_NAMES,
        "dataset_sha256": sha,
        "validation_metrics": metrics,
    }

    (output / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )

    print("\n=== RESULTATS ===")
    print(json.dumps(metadata, indent=2))

print("\nModele sauvegarde avec succes.")
