import hashlib
import json
import time
from pathlib import Path

import joblib
import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    roc_auc_score,
)

from phishing_detection.config import load_config
from phishing_detection.features import (
    FEATURE_NAMES,
    FEATURE_VERSION,
    compute_features,
)

ROOT = Path("data/ticket79")
OUT = ROOT / "processed"

DATASET = OUT / "external_evaluation.csv.gz"
MODEL = ROOT / "hgb_v2.joblib"

metadata = json.loads((ROOT / "model_metadata.json").read_text(encoding="utf-8"))

external_metadata = json.loads((OUT / "external_metadata.json").read_text(encoding="utf-8"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


print("=== VERIFICATIONS ===")

assert sha256(DATASET) == ("069262901869b745d4496d3d3352e128ed25c6ddb993253e2843df9634672dc6")

assert sha256(DATASET) == external_metadata["external_sha256"]
assert FEATURE_VERSION == "v2"
assert FEATURE_NAMES == metadata["feature_names"]
assert len(FEATURE_NAMES) == 12

df = pd.read_csv(DATASET)

assert len(df) == 3804
assert df["URL"].is_unique
assert df["label"].value_counts().to_dict() == {
    0: 1902,
    1: 1902,
}

model = joblib.load(MODEL)

assert model.n_features_in_ == 12
assert list(model.feature_names_in_) == FEATURE_NAMES
assert set(model.classes_) == {0, 1}

config = load_config()
threshold = float(config["inference"]["phishing_threshold"])

assert threshold == 0.5

print("Dataset : OK")
print("Modele : OK")
print("Features : OK")
print("Seuil :", threshold)
print("Run de reference :", metadata["run_id"])

print("\n=== EXTRACTION DES FEATURES ===")

start = time.perf_counter()

X = pd.DataFrame(
    [compute_features(url) for url in df["URL"]],
    columns=FEATURE_NAMES,
)

feature_time = time.perf_counter() - start

assert X.shape == (3804, 12)
assert np.isfinite(X.to_numpy()).all()

print("Dimensions :", X.shape)
print("Temps extraction :", round(feature_time, 4), "s")

print("\n=== PREDICTIONS ===")

positive_index = list(model.classes_).index(0)

start = time.perf_counter()

probabilities = model.predict_proba(X)[:, positive_index]

predictions = np.where(
    probabilities >= threshold,
    0,
    1,
)

prediction_time = time.perf_counter() - start

assert np.isfinite(probabilities).all()
assert ((probabilities >= 0) & (probabilities <= 1)).all()

# Verification du modele sauvegarde dans MLflow.
mlflow.set_tracking_uri("http://localhost:5000")

remote_model = mlflow.sklearn.load_model(metadata["model_uri"])

assert list(remote_model.feature_names_in_) == FEATURE_NAMES
assert list(remote_model.classes_) == list(model.classes_)

np.testing.assert_allclose(
    remote_model.predict_proba(X),
    model.predict_proba(X),
    rtol=1e-10,
    atol=1e-12,
)

print("Parite Joblib / MLflow : OK")

df["prediction"] = predictions
df["proba_phishing"] = probabilities
df["correct"] = df["label"].eq(df["prediction"])

df["error_type"] = np.select(
    [
        df["label"].eq(0) & df["prediction"].eq(1),
        df["label"].eq(1) & df["prediction"].eq(0),
    ],
    ["FN", "FP"],
    default="correct",
)


def evaluate_rows(rows):

    y_true = rows["label"]
    y_pred = rows["prediction"]

    tp, fn, fp, tn = confusion_matrix(
        y_true,
        y_pred,
        labels=[0, 1],
    ).ravel()

    both_classes = y_true.nunique() == 2

    return {
        "n": int(len(rows)),
        "phishing_count": int(tp + fn),
        "legitimate_count": int(tn + fp),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "f1": float(
            f1_score(
                y_true,
                y_pred,
                pos_label=0,
                zero_division=0,
            )
        )
        if tp + fn
        else None,
        "macro_f1": float(
            f1_score(
                y_true,
                y_pred,
                labels=[0, 1],
                average="macro",
                zero_division=0,
            )
        )
        if both_classes
        else None,
        "precision": float(
            precision_score(
                y_true,
                y_pred,
                pos_label=0,
                zero_division=0,
            )
        )
        if tp + fp
        else None,
        "recall": float(tp / (tp + fn)) if tp + fn else None,
        "specificity": float(tn / (tn + fp)) if tn + fp else None,
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred))
        if both_classes
        else None,
        "roc_auc": float(
            roc_auc_score(
                y_true.eq(0).astype(int),
                rows["proba_phishing"],
            )
        )
        if both_classes
        else None,
        "fpr": float(fp / (fp + tn)) if fp + tn else None,
        "fnr": float(fn / (fn + tp)) if fn + tp else None,
        "TP": int(tp),
        "TN": int(tn),
        "FP": int(fp),
        "FN": int(fn),
    }


metrics = evaluate_rows(df)

print("\n=== METRIQUES EXTERNES ===")
print(json.dumps(metrics, indent=2))

print("\n=== COMPARAISON VALIDATION / EXTERNE ===")

comparison = pd.DataFrame(
    [
        {
            "metric": key,
            "validation": metadata["validation_metrics"][key],
            "external": metrics[key],
            "difference_pp": (metrics[key] - metadata["validation_metrics"][key]) * 100,
        }
        for key in ["accuracy", "f1", "precision", "recall"]
    ]
)

print(comparison.to_string(index=False))

print("\n=== MATRICE DE CONFUSION ===")

matrix = pd.DataFrame(
    confusion_matrix(
        df["label"],
        df["prediction"],
        labels=[0, 1],
    ),
    index=["Reel phishing", "Reel legitime"],
    columns=["Predit phishing", "Predit legitime"],
)

print(matrix)

print("\n=== ANALYSES PAR SOUS-GROUPE ===")

df["length_group"] = pd.cut(
    df["url_length"],
    bins=[0, 30, 50, 100, np.inf],
    labels=["1-30", "31-50", "51-100", "101+"],
)

groups = {
    "domain_known": df["domain_in_train"],
    "domain_unknown": ~df["domain_in_train"],
    "https": df["https_audit"],
    "http": ~df["https_audit"],
    "with_path": df["has_path"],
    "without_path": ~df["has_path"],
    "with_query": df["has_query"],
    "without_query": ~df["has_query"],
}

for group in df["length_group"].cat.categories:
    groups[f"length_{group}"] = df["length_group"].eq(group)

subgroup_results = []

for name, mask in groups.items():
    rows = df.loc[mask]

    if rows.empty:
        continue

    result = evaluate_rows(rows)
    result["group"] = name
    subgroup_results.append(result)

subgroups = pd.DataFrame(subgroup_results)

print(
    subgroups[
        [
            "group",
            "n",
            "phishing_count",
            "legitimate_count",
            "accuracy",
            "f1",
            "recall",
            "fpr",
        ]
    ]
    .round(4)
    .to_string(index=False)
)

print("\n=== SELECTION DE 10 ERREURS ===")

errors = df.loc[~df["correct"]].copy()

# Cas a forte confiance dans chaque type d'erreur.
# Cette selection est illustrative, pas representative.
errors["wrong_confidence"] = np.where(
    errors["error_type"].eq("FN"),
    1 - errors["proba_phishing"],
    errors["proba_phishing"],
)

fn = (
    errors.loc[errors["error_type"].eq("FN")]
    .sort_values(
        "wrong_confidence",
        ascending=False,
    )
    .head(5)
)

fp = (
    errors.loc[errors["error_type"].eq("FP")]
    .sort_values(
        "wrong_confidence",
        ascending=False,
    )
    .head(5)
)

selected = pd.concat([fn, fp])

if len(selected) < 10:
    remaining = errors.loc[~errors["sample_id"].isin(selected["sample_id"])].sort_values(
        "wrong_confidence", ascending=False
    )

    selected = pd.concat(
        [
            selected,
            remaining.head(10 - len(selected)),
        ]
    )

# Aucune URL brute dans les resultats affiches.
safe_columns = [
    "sample_id",
    "label",
    "prediction",
    "error_type",
    "proba_phishing",
    "wrong_confidence",
    "domain_in_train",
    "https_audit",
    "has_path",
    "has_query",
    "url_length",
]

selected_features = X.loc[selected.index].drop(columns=["url_length"])

error_analysis = pd.concat(
    [
        selected[safe_columns],
        selected_features,
    ],
    axis=1,
)

print(error_analysis.round(4).to_string(index=False))

print("\n=== SAUVEGARDE ===")

# JSON plutôt que CSV : aucun fichier CSV n'est versionné dans le dépôt.
comparison.to_json(OUT / "metrics_comparison.json", orient="records", indent=2, force_ascii=False)
subgroups.to_json(OUT / "subgroup_metrics.json", orient="records", indent=2, force_ascii=False)
matrix.to_json(OUT / "confusion_matrix.json", orient="index", indent=2, force_ascii=False)
error_analysis.to_json(OUT / "ten_errors.json", orient="records", indent=2, force_ascii=False)

# Predictions sans URL ni domaine brut.
df[
    [
        "sample_id",
        "label",
        "prediction",
        "proba_phishing",
        "correct",
        "error_type",
    ]
].to_csv(
    OUT / "external_predictions.csv.gz",
    index=False,
    compression="gzip",
)

results = {
    "model_run_id": metadata["run_id"],
    "model_uri": metadata["model_uri"],
    "model_sha256": sha256(MODEL),
    "external_sha256": sha256(DATASET),
    "feature_version": FEATURE_VERSION,
    "feature_names": FEATURE_NAMES,
    "threshold": threshold,
    "validation_metrics": metadata["validation_metrics"],
    "external_metrics": metrics,
    "feature_extraction_seconds": feature_time,
    "prediction_seconds": prediction_time,
    "retrained": False,
    "error_selection": "highest_wrong_confidence_per_type",
}

(OUT / "evaluation_results.json").write_text(
    json.dumps(results, indent=2),
    encoding="utf-8",
)

mlflow.set_experiment("ticket79-real-urls")

with mlflow.start_run(run_name="hgb_v2_external_evaluation") as run:
    mlflow.set_tags(
        {
            "reference_run_id": metadata["run_id"],
            "feature_version": FEATURE_VERSION,
            "evaluation_type": "external",
            "external_sha256": sha256(DATASET),
            "model_sha256": sha256(MODEL),
        }
    )

    mlflow.log_params(
        {
            "threshold": threshold,
            "external_rows": len(df),
            "retrained": False,
        }
    )

    mlflow.log_metrics({key: float(value) for key, value in metrics.items() if value is not None})

    for filename in [
        "evaluation_results.json",
        "metrics_comparison.json",
        "subgroup_metrics.json",
        "confusion_matrix.json",
        "ten_errors.json",
    ]:
        mlflow.log_artifact(str(OUT / filename))

    print("MLflow evaluation run :", run.info.run_id)

print("\nEvaluation terminee.")
print("Aucun reentrainement.")
print("Aucune URL cible visitee.")
