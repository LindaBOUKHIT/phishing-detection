"""Unit and opt-in real-data tests for the shared validator."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
import yaml
from pandas.testing import assert_frame_equal

from phishing_detection.config import load_config
from phishing_detection.data import ConfigurationError, DataConfig, DatasetValidationError
from phishing_detection.data.loader import validate_dataset
from phishing_detection.data.validation import DataValidator


@pytest.fixture
def clean() -> pd.DataFrame:
    return pd.DataFrame({"URL": ["https://example.test", "example.test/path"], "label": [1, 0]})


def test_clean_data_and_no_mutation(clean: pd.DataFrame) -> None:
    original = clean.copy(deep=True)
    assert DataValidator().validate(clean) is None
    assert_frame_equal(clean, original)


@pytest.mark.parametrize("column", ["URL", "label"])
def test_missing_column(clean: pd.DataFrame, column: str) -> None:
    with pytest.raises(DatasetValidationError, match="Colonnes obligatoires"):
        DataValidator().validate(clean.drop(columns=column))


def test_empty(clean: pd.DataFrame) -> None:
    with pytest.raises(DatasetValidationError, match="Dataset vide"):
        DataValidator().validate(clean.iloc[:0])


def test_duplicate_column(clean: pd.DataFrame) -> None:
    duplicate = pd.concat([clean, clean[["URL"]]], axis=1)
    with pytest.raises(DatasetValidationError, match="dupliqués"):
        DataValidator().validate(duplicate)


@pytest.mark.parametrize(
    ("column", "values", "message"),
    [
        ("label", [1, 5], "hors de 0 et 1"),
        ("label", ["1", "0"], "type attendu integer"),
        ("label", [True, False], "type attendu integer"),
        ("label", [1.0, 0.0], "type attendu integer"),
        ("label", [1, None], "valeurs manquantes"),
        ("URL", ["example.test", None], "valeurs manquantes"),
        ("URL", ["example.test", "   "], "URL vide"),
        ("URL", ["example.test", 42], "type attendu string"),
    ],
)
def test_bad_values(clean: pd.DataFrame, column: str, values: list, message: str) -> None:
    clean[column] = values
    with pytest.raises(DatasetValidationError, match=message):
        DataValidator().validate(clean)


def test_nonstandard_urls_are_not_rejected() -> None:
    frame = pd.DataFrame({"URL": ["not an URL", "example.test", "a" * 10000], "label": [0, 1, 0]})
    DataValidator().validate(frame)


@pytest.mark.parametrize(("missing", "accepted"), [(0, True), (1, True), (2, False)])
def test_missing_threshold(missing: int, accepted: bool) -> None:
    config = DataConfig(
        required_columns=("URL", "label", "score"),
        max_missing_ratio=0.25,
        column_types={"score": "number"},
    )
    frame = pd.DataFrame(
        {
            "URL": ["example.test"] * 4,
            "label": [1, 0, 1, 0],
            "score": [None] * missing + [2.0] * (4 - missing),
        }
    )
    if accepted:
        DataValidator(config).validate(frame)
    else:
        with pytest.raises(DatasetValidationError, match="score.*seuil"):
            DataValidator(config).validate(frame)


def test_essential_fields_never_nullable(clean: pd.DataFrame) -> None:
    config = DataConfig(max_missing_ratio=1.0)
    clean["URL"] = [None, "example.test"]
    with pytest.raises(DatasetValidationError, match="URL.*valeurs manquantes"):
        DataValidator(config).validate(clean)


@pytest.mark.parametrize("value", [float("inf"), float("-inf")])
def test_infinity(clean: pd.DataFrame, value: float) -> None:
    clean["score"] = [value, 1.0]
    config = DataConfig(
        required_columns=("URL", "label", "score"), column_types={"score": "number"}
    )
    with pytest.raises(DatasetValidationError, match="score.*infinie"):
        DataValidator(config).validate(clean)


@pytest.mark.parametrize(
    "changes",
    [
        {"max_missing_ratio": -0.1},
        {"max_missing_ratio": float("nan")},
        {"max_missing_ratio": True},
        {"required_columns": ("URL",)},
        {"required_columns": ("URL", "label", "URL")},
        {"column_types": {"URL": "integer"}},
        {"column_types": {"unknown": "number"}},
        {"allowed_labels": (0, 1, 2)},
        {"allowed_labels": (False, True)},
    ],
)
def test_bad_configuration(changes: dict) -> None:
    with pytest.raises(ConfigurationError):
        DataValidator(replace(DataConfig(), **changes))


def test_yaml_config_is_respected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = load_config()
    config["validation"]["required_columns"].append("score")
    config["validation"]["column_types"] = {"URL": "string", "label": "integer", "score": "number"}
    config["validation"]["max_missing_ratio"] = 0.5
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    validator = DataValidator()
    assert validator.max_missing_ratio == 0.5
    frame = pd.DataFrame({"URL": ["a.test", "b.test"], "label": [0, 1], "score": [None, 1.0]})
    validator.validate(frame)
    frame["score"] = ["bad", "bad"]
    with pytest.raises(DatasetValidationError, match="score.*type attendu"):
        validator.validate(frame)


def test_dirty_fixture() -> None:
    path = Path(__file__).parent / "fixtures" / "dirty_dataset.json"
    frame = pd.DataFrame(json.loads(path.read_text(encoding="utf-8")))
    with pytest.raises(DatasetValidationError, match="hors de 0 et 1"):
        DataValidator().validate(frame)
    with pytest.raises(DatasetValidationError, match="Colonnes obligatoires"):
        DataValidator().validate(frame.drop(columns="URL"))


def test_ingestion_reuses_generic_rules(clean: pd.DataFrame) -> None:
    config = DataConfig(expected_row_count=None, expected_label_counts=None)
    validate_dataset(clean, config)
    clean["URL"] = ["", "example.test"]
    with pytest.raises(DatasetValidationError, match="URL vide"):
        validate_dataset(clean, config)


@pytest.mark.skipif(os.getenv("RUN_DATA_VALIDATION_INTEGRATION") != "1", reason="Opt-in local CSV")
def test_real_dataset_and_dirty_copy() -> None:
    path = Path("data/PhiUSIIL_Phishing_URL_Dataset.csv")
    frame = pd.read_csv(path, low_memory=False)
    validator = DataValidator()
    validator.validate(frame)
    dirty = frame.head(10).copy(deep=True)
    dirty.loc[dirty.index[0], "label"] = 7
    with pytest.raises(DatasetValidationError, match="hors de 0 et 1"):
        validator.validate(dirty)
    with pytest.raises(DatasetValidationError, match="Colonnes obligatoires"):
        validator.validate(dirty.drop(columns="URL"))
