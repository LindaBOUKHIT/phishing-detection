from pathlib import Path

import mlflow
import pandas as pd
import pytest
from mlflow.tracking import MlflowClient
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES
from phishing_detection.training import register as registry
from phishing_detection.training.register import should_promote


@pytest.mark.parametrize(
    ("accuracy", "f1", "champion_f1", "expected"),
    [
        (0.8, 0.75, None, True),
        (0.79, 0.9, None, False),
        (0.9, 0.74, None, False),
        (0.9, 0.8, 0.8, False),
        (0.9, 0.81, 0.8, True),
    ],
)
def test_should_promote(
    accuracy: float, f1: float, champion_f1: float | None, expected: bool
) -> None:
    metrics = {"accuracy": accuracy, "f1": f1}
    thresholds = {"min_accuracy": 0.8, "min_f1": 0.75}
    assert should_promote(metrics, thresholds, champion_f1) is expected


def test_registry_records_both_promotion_decisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = load_config()
    name = config["mlflow"]["registered_model"]
    uri = f"sqlite:///{(tmp_path / 'registry.db').as_posix()}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_ARTIFACT_ROOT", str(tmp_path / "artifacts"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(registry, "check_output", lambda *args, **kwargs: "test-commit")
    dataset_versions = []

    def load_data_config(*, dataset_version: str) -> None:
        dataset_versions.append(dataset_version)

    monkeypatch.setattr(registry, "load_data_config", load_data_config)
    monkeypatch.setattr(registry, "get_s3_client", lambda *_: None)
    monkeypatch.setattr(registry, "load_dataset", lambda *_: pd.DataFrame())
    monkeypatch.setattr(registry, "get_dataset_hash", lambda *_: "test-data-hash")

    x_test = pd.DataFrame(
        [(i, 1, 0) + (0,) * (len(FEATURE_NAMES) - 3) for i in range(20)],
        columns=FEATURE_NAMES,
    )
    y_test = pd.Series([0] * 10 + [1] * 10)
    x_train = x_test.copy()
    weak_labels = [0] * 8 + [1] * 12
    strong_labels = [0] * 10 + [1] * 10
    candidates = iter((weak_labels, weak_labels, strong_labels, strong_labels))

    def fit_candidate(*_: object) -> tuple[Pipeline, pd.DataFrame, pd.Series]:
        pipeline = Pipeline([("classifier", LogisticRegression(C=100.0))])
        return pipeline.fit(x_train, next(candidates)), x_test, y_test

    monkeypatch.setattr(registry, "fit_with_test_set", fit_candidate)
    old_uri = mlflow.get_tracking_uri()
    try:
        assert registry.register(config) == ("1", True)
        assert registry.register(config) == ("2", False)
        client = MlflowClient()
        assert str(client.get_model_version_by_alias(name, "champion").version) == "1"
        assert str(client.get_model_version_by_alias(name, "challenger").version) == "2"
        assert registry.register(config) == ("3", True)
        champion = client.get_model_version_by_alias(name, "champion")
        challenger = client.get_model_version_by_alias(name, "challenger")
        assert str(champion.version) == "3"
        run = client.get_run(champion.run_id)
        rejected_run = client.get_run(challenger.run_id)
        assert run.data.tags["compared_champion_version"] == "1"
        assert run.data.metrics["champion_f1"] == rejected_run.data.metrics["f1"]
        assert run.data.metrics["f1"] > run.data.metrics["champion_f1"]
        assert rejected_run.data.tags["promotion_decision"] == "challenger"

        x_train = x_train.assign(new_feature=0)
        x_test = x_test.assign(new_feature=0)
        monkeypatch.setattr(registry, "FEATURE_NAMES", [*FEATURE_NAMES, "new_feature"])
        monkeypatch.setattr(
            registry, "compute_features", lambda url: dict.fromkeys(registry.FEATURE_NAMES, 0)
        )
        assert registry.register(config, dataset_version="v1") == ("4", True)
        migrated = client.get_model_version_by_alias(name, "champion")
        assert str(migrated.version) == "4"
        migration_run = client.get_run(migrated.run_id)
        assert migration_run.data.tags["comparison_status"] == "incompatible_champion_features"
        assert migration_run.data.tags["promotion_decision"] == "champion"
        assert "champion_f1" not in migration_run.data.metrics
        assert dataset_versions == ["v0", "v0", "v0", "v1"]
        assert rejected_run.data.tags["evaluation_split"] == "test"
        assert rejected_run.data.params["test_size"] == str(config["data"]["test_size"])
        assert migration_run.data.tags["dataset_version"] == "v1"
        assert migration_run.data.tags["feature_version"] == config["mlflow"]["feature_version"]
        assert migration_run.data.tags["evaluation_split"] == "validation"
        assert migration_run.data.params["evaluation_rows"] == str(len(y_test))
        assert "test_size" not in migration_run.data.params
    finally:
        mlflow.set_tracking_uri(old_uri)


def test_git_commit_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_COMMIT", "abc123")
    assert registry.get_git_commit() == "abc123"


def test_git_commit_without_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GIT_COMMIT", raising=False)

    def no_git(*args: object, **kwargs: object) -> str:
        raise FileNotFoundError("git")

    monkeypatch.setattr(registry, "check_output", no_git)
    assert registry.get_git_commit() == "unknown"
