import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from phishing_detection.config import load_config
from phishing_detection.data import DatasetValidationError
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.training.train import train


def test_train_uses_url_features_and_preserves_c4_class_labels() -> None:
    urls = [f"http://unsafe{i}.test" for i in range(20)]
    urls += [f"https://safe{i}.test" for i in range(20)]
    dataset = pd.DataFrame({"URL": urls, "label": [0] * 20 + [1] * 20})

    model, metrics = train(dataset, load_config())

    assert model.feature_names_in_.tolist() == FEATURE_NAMES
    assert model.classes_.tolist() == [0, 1]
    assert metrics == dict.fromkeys(("accuracy", "f1", "precision", "recall"), 1.0)
def test_pipeline_contains_preprocessor():
    dataset = pd.DataFrame({
        "URL": (
            [f"http://unsafe{i}.test" for i in range(20)]
            + [f"https://safe{i}.test" for i in range(20)]
        ),
        "label": [0] * 20 + [1] * 20,
    })

    model, _ = train(dataset, load_config())

    assert "preprocessor" in model.named_steps
    assert "classifier" in model.named_steps
    assert isinstance(
        model.named_steps["preprocessor"],
        StandardScaler,
    )


def test_preprocessor_fitted_only_on_train():
    config = load_config()

    dataset = pd.DataFrame({
        "URL": (
            ["http://" + "a" * i + ".test" for i in range(1, 21)]
            + ["https://" + "b" * i + ".test" for i in range(21, 41)]
        ),
        "label": [0] * 20 + [1] * 20,
    })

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
    dataset = pd.DataFrame({
        "URL": ["https://example.com", "", "http://unsafe.test"],
        "label": [1, 0, 0],
    })

    with pytest.raises(DatasetValidationError):
        train(dataset, load_config())


def test_duplicates_removed_before_training():
    config = load_config()

    dataset = pd.DataFrame({
        "URL": (
            [f"http://unsafe{i}.test" for i in range(20)]
            + [f"https://safe{i}.test" for i in range(20)]
        ),
        "label": [0] * 20 + [1] * 20,
    })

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