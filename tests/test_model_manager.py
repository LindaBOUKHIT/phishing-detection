from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import MagicMock

import pytest

from phishing_detection.inference import model_manager
from phishing_detection.inference.model import (
    ChampionNotFoundError,
    MLflowUnavailableError,
    ModelLoadingError,
)
from phishing_detection.inference.model_manager import ModelManager


@pytest.fixture
def manager():
    return ModelManager()


@pytest.fixture
def mock_mlflow(monkeypatch):
    """Simule les interactions avec MLflow."""

    get_version = MagicMock(return_value="1")
    load_model = MagicMock(return_value=MagicMock())

    monkeypatch.setattr(
        model_manager,
        "get_champion_version",
        get_version,
    )

    monkeypatch.setattr(
        model_manager,
        "load_model_version",
        load_model,
    )

    return get_version, load_model


def test_initial_state(manager):
    """Aucun modèle avant le premier chargement."""

    assert manager.get_model() == (None, None)


def test_first_model_loading(manager, mock_mlflow):
    """Charge le premier champion."""

    get_version, load_model = mock_mlflow

    assert manager.refresh() is True

    model, version = manager.get_model()

    assert model is load_model.return_value
    assert version == "1"

    get_version.assert_called_once()
    load_model.assert_called_once_with("1")


def test_same_version_not_reloaded(manager, mock_mlflow):
    """Ne recharge pas un champion inchangé."""

    _, load_model = mock_mlflow

    assert manager.refresh() is True
    assert manager.refresh() is False

    load_model.assert_called_once_with("1")


def test_new_champion_reloaded(manager, mock_mlflow):
    """Remplace le modèle après une promotion."""

    get_version, load_model = mock_mlflow

    old_model = MagicMock()
    new_model = MagicMock()

    manager.set_model(old_model, "1")

    get_version.return_value = "2"
    load_model.return_value = new_model

    assert manager.refresh() is True
    assert manager.get_model() == (new_model, "2")

    load_model.assert_called_once_with("2")


def test_mlflow_unavailable_keeps_model(manager, mock_mlflow):
    """Conserve le champion si MLflow devient inaccessible."""

    get_version, load_model = mock_mlflow

    old_model = MagicMock()

    manager.set_model(old_model, "1")

    get_version.side_effect = MLflowUnavailableError(
        "MLflow indisponible"
    )

    assert manager.refresh() is False
    assert manager.get_model() == (old_model, "1")

    load_model.assert_not_called()


def test_missing_champion_keeps_model(manager, mock_mlflow):
    """Conserve le modèle si l'alias champion disparaît."""

    get_version, load_model = mock_mlflow

    old_model = MagicMock()

    manager.set_model(old_model, "1")

    get_version.side_effect = ChampionNotFoundError(
        "Aucun champion disponible"
    )

    assert manager.refresh() is False
    assert manager.get_model() == (old_model, "1")

    load_model.assert_not_called()


def test_loading_failure_keeps_model(manager, mock_mlflow):
    """Conserve l'ancien modèle si le nouveau ne se charge pas."""

    get_version, load_model = mock_mlflow

    old_model = MagicMock()

    manager.set_model(old_model, "1")

    get_version.return_value = "2"

    load_model.side_effect = ModelLoadingError(
        "Impossible de charger la version 2"
    )

    assert manager.refresh() is False
    assert manager.get_model() == (old_model, "1")

    load_model.assert_called_once_with("2")


def test_mlflow_unavailable_at_startup(manager, mock_mlflow):
    """Ne plante pas si MLflow est inaccessible au démarrage."""

    get_version, load_model = mock_mlflow

    get_version.side_effect = MLflowUnavailableError(
        "MLflow indisponible"
    )

    assert manager.refresh() is False
    assert manager.get_model() == (None, None)

    load_model.assert_not_called()


def test_recovery_after_mlflow_failure(manager, mock_mlflow):
    """Charge le champion lorsque MLflow redevient disponible."""

    get_version, load_model = mock_mlflow

    get_version.side_effect = MLflowUnavailableError(
        "MLflow indisponible"
    )

    assert manager.refresh() is False
    assert manager.get_model() == (None, None)

    get_version.side_effect = None
    get_version.return_value = "2"

    assert manager.refresh() is True
    assert manager.get_model() == (
        load_model.return_value,
        "2",
    )


def test_champion_rollback(manager, mock_mlflow):
    """Autorise le retour à une ancienne version."""

    get_version, load_model = mock_mlflow

    manager.set_model(MagicMock(), "3")

    get_version.return_value = "2"

    assert manager.refresh() is True
    assert manager.get_model() == (
        load_model.return_value,
        "2",
    )

    load_model.assert_called_once_with("2")


def test_old_model_available_during_reload(manager, mock_mlflow):
    """Le modèle actif reste accessible pendant le chargement."""

    get_version, load_model = mock_mlflow

    old_model = MagicMock()
    new_model = MagicMock()

    loading_started = Event()
    allow_loading = Event()

    manager.set_model(old_model, "1")

    get_version.return_value = "2"

    def slow_loading(version):
        loading_started.set()

        if not allow_loading.wait(timeout=5):
            raise TimeoutError("Chargement trop long")

        return new_model

    load_model.side_effect = slow_loading

    with ThreadPoolExecutor(max_workers=2) as executor:
        refresh_future = executor.submit(manager.refresh)

        try:
            assert loading_started.wait(timeout=5)

            read_future = executor.submit(manager.get_model)

            assert read_future.result(timeout=2) == (
                old_model,
                "1",
            )

        finally:
            allow_loading.set()

        assert refresh_future.result(timeout=5) is True

    assert manager.get_model() == (new_model, "2")

def test_incompatible_new_champion_keeps_model(manager, monkeypatch):
    """Un nouveau @champion entraîné sur d'autres features n'est jamais servi (TICKET-54)."""
    import pandas as pd
    from sklearn.linear_model import LogisticRegression

    from phishing_detection.features import FEATURE_NAMES
    from phishing_detection.inference import model as model_module

    columns = FEATURE_NAMES[:-1]  # une feature en moins : ancienne version
    x = pd.DataFrame([[i % 2] * len(columns) for i in range(4)], columns=columns)
    incompatible = LogisticRegression().fit(x, [0, 1, 0, 1])
    monkeypatch.setattr(model_manager, "get_champion_version", MagicMock(return_value="2"))
    monkeypatch.setattr(model_manager, "load_model_version", model_module.load_model_version)
    monkeypatch.setattr(
        model_module.mlflow.sklearn, "load_model", MagicMock(return_value=incompatible)
    )
    old_model = MagicMock()
    manager.set_model(old_model, "1")

    assert manager.refresh() is False
    assert manager.get_model() == (old_model, "1")


def test_new_champion_with_other_feature_version_keeps_model(manager, monkeypatch):
    """Mêmes colonnes mais tag feature_version différent : le rechargement est refusé."""
    import pandas as pd
    from sklearn.linear_model import LogisticRegression

    from phishing_detection.features import FEATURE_NAMES
    from phishing_detection.inference import model as model_module

    x = pd.DataFrame([[i % 2] * len(FEATURE_NAMES) for i in range(4)], columns=FEATURE_NAMES)
    same_columns = LogisticRegression().fit(x, [0, 1, 0, 1])
    monkeypatch.setattr(model_manager, "get_champion_version", MagicMock(return_value="2"))
    monkeypatch.setattr(model_manager, "load_model_version", model_module.load_model_version)
    monkeypatch.setattr(
        model_module.mlflow.sklearn, "load_model", MagicMock(return_value=same_columns)
    )
    monkeypatch.setattr(model_module, "get_model_feature_version", MagicMock(return_value="v0"))
    old_model = MagicMock()
    manager.set_model(old_model, "1")

    assert manager.refresh() is False
    assert manager.get_model() == (old_model, "1")
