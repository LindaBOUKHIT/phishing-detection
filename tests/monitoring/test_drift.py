"""Tests du calcul de dérive (TICKET-66), sur SQLite et données simulées."""

import random

import pandas as pd
import pytest
from sqlalchemy import select

from phishing_detection.features import FEATURE_NAMES
from phishing_detection.monitoring.db import drift_table, get_engine, predictions_table
from phishing_detection.monitoring.drift import (
    DATASET_ROW,
    DriftResult,
    FeatureDrift,
    build_features_frame,
    compute_drift,
    is_value_drifted,
    load_current,
    write_drift,
)
from phishing_detection.monitoring.simulate import drifted_url, insert_predictions, normal_url


@pytest.fixture
def engine(tmp_path):
    return get_engine(f"sqlite:///{tmp_path / 'monitoring.db'}")


def _frame(make_url, count: int, seed: int) -> pd.DataFrame:
    rng = random.Random(seed)
    return build_features_frame(make_url(rng) for _ in range(count))


def test_build_features_frame_has_feature_columns_in_order():
    frame = build_features_frame(["https://a.com", "http://b.c.d"])
    assert list(frame.columns) == FEATURE_NAMES
    assert frame.loc[1, "num_dots"] == 2


@pytest.mark.parametrize(
    ("method", "value", "expected"),
    [
        ("K-S p_value", 0.01, True),
        ("K-S p_value", 0.5, False),
        ("Wasserstein distance (normed)", 0.3, True),
        ("Jensen-Shannon distance", 0.01, False),
    ],
)
def test_is_value_drifted_follows_evidently_rule(method, value, expected):
    assert is_value_drifted(method, value, threshold=0.1) is expected


def test_no_drift_on_same_distribution():
    reference = _frame(normal_url, 600, seed=1)
    current = _frame(normal_url, 200, seed=2)
    result, _ = compute_drift(reference, current, drift_threshold=0.3)
    assert {f.feature for f in result.features} == set(FEATURE_NAMES)
    assert not result.is_drifted


def test_drift_detected_on_very_different_urls():
    reference = _frame(normal_url, 600, seed=1)
    current = _frame(drifted_url, 200, seed=2)
    result, snapshot = compute_drift(reference, current, drift_threshold=0.3)
    assert result.is_drifted
    assert result.drift_share == 1.0
    assert "<html" in snapshot.get_html_str(as_iframe=False).lower()


def test_load_current_reads_latest_predictions(engine):
    insert_predictions(engine, 5, drift=False)
    insert_predictions(engine, 3, drift=True)
    current = load_current(engine, window=4)
    assert list(current.columns) == FEATURE_NAMES
    assert len(current) == 4
    # les 3 plus récentes sont les URLs en dérive (beaucoup de points dans l'hôte)
    assert all(dots >= 5 for dots in current["num_dots"].tolist()[:3])


def test_load_current_skips_predictions_from_older_feature_versions(engine):
    """Une ligne enregistrée avec moins de features (ancienne version) est ignorée."""
    insert_predictions(engine, 3, drift=False)
    old_features = {"url_length": 20, "obsolete_feature": 1}
    with engine.begin() as connection:
        connection.execute(
            predictions_table.insert().values(
                url="http://old.test",
                features=old_features,
                label="legitimate",
                proba_phishing=0.1,
                model_version="0",
            )
        )

    current = load_current(engine, window=10)

    assert len(current) == 3
    assert not current.isna().any().any()


def test_write_drift_adds_one_row_per_feature_plus_dataset(engine):
    result = DriftResult(
        features=[FeatureDrift("url_length", 0.8, "Wasserstein distance (normed)", 0.1, True)],
        drift_share=1.0,
        is_drifted=True,
        reference_rows=10,
        current_rows=10,
    )
    assert write_drift(engine, result) == 2
    with engine.connect() as connection:
        rows = connection.execute(select(drift_table.c.feature, drift_table.c.is_drifted)).all()
    assert sorted(rows) == [(DATASET_ROW, True), ("url_length", True)]


def test_run_forever_keeps_going_after_an_error(monkeypatch):
    from phishing_detection.monitoring import drift

    calls = []

    def flaky_run(config_path=None):
        calls.append(config_path)
        if len(calls) == 1:
            raise RuntimeError("base pas prête")

    monkeypatch.setattr(drift, "run", flaky_run)
    monkeypatch.setattr(drift.time, "sleep", lambda seconds: None)
    drift.run_forever(interval_seconds=1, max_runs=3)
    assert len(calls) == 3
