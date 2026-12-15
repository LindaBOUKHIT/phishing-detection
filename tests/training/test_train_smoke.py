import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from phishing_detection.config import load_config as _project_config
from phishing_detection.data import DatasetValidationError
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.inference.explain import REFERENCE_ATTRIBUTE
from phishing_detection.training.train import train


def load_config() -> dict:
    """Config du projet avec la régression logistique : ces petits jeux (40 URLs) sont trop
    courts pour les feuilles du gradient boosting, testé à part (test_train.py)."""
    config = _project_config()
    config["model"] = {"name": "logistic_regression", "params": {}}
    return config


def test_train_uses_url_features_and_preserves_c4_class_labels() -> None:
    urls = [f"http://unsafe{i}.test" for i in range(20)]
    urls += [f"https://safe{i}.test" for i in range(20)]
    dataset = pd.DataFrame({"URL": urls, "label": [0] * 20 + [1] * 20})

    model, metrics = train(dataset, load_config())

    assert model.feature_names_in_.tolist() == FEATURE_NAMES
    assert model.classes_.tolist() == [0, 1]
    assert metrics == dict.fromkeys(("accuracy", "f1", "precision", "recall"), 1.0)


def test_pipeline_contains_preprocessor():
    dataset = pd.DataFrame(
        {
            "URL": (
                [f"http://unsafe{i}.test" for i in range(20)]
                + [f"https://safe{i}.test" for i in range(20)]
            ),
            "label": [0] * 20 + [1] * 20,
        }
    )

    model, _ = train(dataset, load_config())

    assert "preprocessor" in model.named_steps
    assert "classifier" in model.named_steps
    assert isinstance(
        model.named_steps["preprocessor"],
        StandardScaler,
    )


def test_preprocessor_fitted_only_on_train():
    config = load_config()

    dataset = pd.DataFrame(
        {
            "URL": (
                ["http://" + "a" * i + ".test" for i in range(1, 21)]
                + ["https://" + "b" * i + ".test" for i in range(21, 41)]
            ),
            "label": [0] * 20 + [1] * 20,
        }
    )

    features = pd.DataFrame(
        [compute_features(url) for url in dataset["URL"]],
        columns=FEATURE_NAMES,
    )

    x_train, _, _, _ = train_test_split(
        features,
        dataset["label"],
        test_size=config["data"]["test_size"],
        random_state=config["data"]["random_state"],
        stratify=dataset["label"],
    )

    model, _ = train(dataset, config)

    scaler = model.named_steps["preprocessor"]

    np.testing.assert_allclose(
        scaler.mean_,
        x_train.mean().to_numpy(),
    )

    assert scaler.n_samples_seen_ == len(x_train)


def test_validation_before_cleaning():
    dataset = pd.DataFrame(
        {
            "URL": ["https://example.com", "", "http://unsafe.test"],
            "label": [1, 0, 0],
        }
    )

    with pytest.raises(DatasetValidationError):
        train(dataset, load_config())


def test_duplicates_removed_before_training():
    config = load_config()

    dataset = pd.DataFrame(
        {
            "URL": (
                [f"http://unsafe{i}.test" for i in range(20)]
                + [f"https://safe{i}.test" for i in range(20)]
            ),
            "label": [0] * 20 + [1] * 20,
        }
    )

    duplicated_dataset = pd.concat(
        [dataset, dataset],
        ignore_index=True,
    )

    model, _ = train(duplicated_dataset, config)

    scaler = model.named_steps["preprocessor"]

    _, x_test, _, _ = train_test_split(
        dataset["URL"],
        dataset["label"],
        test_size=config["data"]["test_size"],
        random_state=config["data"]["random_state"],
        stratify=dataset["label"],
    )

    assert scaler.n_samples_seen_ == len(dataset) - len(x_test)


def test_partitioned_dataset_does_not_read_reserved_test(monkeypatch):
    from phishing_detection import features as shared_features

    calls = []

    def recording_features(url):
        assert not url.endswith("reserved.test")
        calls.append(url)
        return shared_features.compute_features(url)

    monkeypatch.setattr("phishing_detection.training.train.compute_features", recording_features)
    dataset = pd.DataFrame(
        {
            "URL": [
                "http://a.test",
                "https://b.test",
                "http://c.test",
                "https://d.test",
                "http://bad.reserved.test",
                "https://good.reserved.test",
            ],
            "label": [0, 1, 0, 1, 0, 1],
            "group": ["a", "b", "c", "d", "e", "f"],
            "source": ["PhiUSIIL"] * 6,
            "split": ["train", "train", "validation", "validation", "test", "test"],
        }
    )
    model, _ = train(dataset, load_config())
    assert calls == dataset["URL"].tolist()[:4]
    scaler = model.named_steps["preprocessor"]
    expected = pd.DataFrame(
        [shared_features.compute_features(url) for url in dataset["URL"].iloc[:2]],
        columns=FEATURE_NAMES,
    )
    np.testing.assert_allclose(scaler.mean_, expected.mean().to_numpy())
    assert scaler.n_samples_seen_ == 2


@pytest.mark.parametrize("problem", ["duplicate", "group_leak", "missing_split"])
def test_partitioned_dataset_rejects_invalid_structure_before_cleaning(problem):
    dataset = pd.DataFrame(
        {
            "URL": [
                "http://a.test",
                "https://b.test",
                "http://c.test",
                "https://d.test",
                "http://e.test",
                "https://f.test",
            ],
            "label": [0, 1, 0, 1, 0, 1],
            "source": ["PhiUSIIL"] * 6,
            "group": list("abcdef"),
            "split": ["train", "train", "validation", "validation", "test", "test"],
        }
    )
    if problem == "duplicate":
        dataset.loc[2, "URL"] = dataset.loc[0, "URL"]
    elif problem == "group_leak":
        dataset.loc[2, "group"] = dataset.loc[0, "group"]
    else:
        dataset = dataset.drop(columns="split")
    with pytest.raises(DatasetValidationError):
        train(dataset, load_config())


def test_explanation_reference_is_the_train_median():
    """La référence des explications vient du train seul (pas de fuite du holdout)."""
    config = load_config()
    dataset = pd.DataFrame(
        {
            "URL": (
                ["http://" + "a" * i + ".test" for i in range(1, 21)]
                + ["https://" + "b" * i + ".test" for i in range(21, 41)]
            ),
            "label": [0] * 20 + [1] * 20,
        }
    )
    rows = [compute_features(url) for url in dataset["URL"]]
    features = pd.DataFrame(rows, columns=FEATURE_NAMES)
    x_train, _, _, _ = train_test_split(
        features,
        dataset["label"],
        test_size=config["data"]["test_size"],
        random_state=config["data"]["random_state"],
        stratify=dataset["label"],
    )

    model, _ = train(dataset, config)

    assert getattr(model, REFERENCE_ATTRIBUTE) == x_train.median().to_dict()
