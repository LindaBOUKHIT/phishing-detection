"""Tests unitaires de l'entraînement (TICKET-61).

Petits jeux de données fabriqués, sans MLflow ni S3.
"""

import copy

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.pipeline import Pipeline

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.training.train import (
    CLASSIFIERS,
    PHISHING_LABEL,
    SKOPS_TRUSTED_TYPES,
    build_classifier,
    train,
)


def make_dataset(n_phishing: int = 30, n_legit: int = 30) -> pd.DataFrame:
    """URLs phishing (label 0) et légitimes (label 1) faciles à séparer."""
    urls = [f"http://login-verify{i}.unsafe-{i}.test/account?id={i}" for i in range(n_phishing)]
    urls += [f"https://www.safe{i}.org" for i in range(n_legit)]
    labels = [PHISHING_LABEL] * n_phishing + [1 - PHISHING_LABEL] * n_legit
    return pd.DataFrame({"URL": urls, "label": labels})


@pytest.fixture
def config() -> dict:
    """Config du projet avec la régression logistique : ces tests lisent ses coefficients."""
    config = copy.deepcopy(load_config())
    config["model"] = {"name": "logistic_regression", "params": {}}
    return config


@pytest.fixture
def spy_pipeline(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Enregistre les lignes vues par fit() et par predict()."""
    seen: dict = {}
    original_fit = Pipeline.fit
    original_predict = Pipeline.predict

    def fit(self, x, y=None, **kwargs):
        seen["fit_x"], seen["fit_y"] = x.copy(), y.copy()
        return original_fit(self, x, y, **kwargs)

    def predict(self, x, **kwargs):
        seen["predict_x"] = x.copy()
        return original_predict(self, x, **kwargs)

    monkeypatch.setattr(Pipeline, "fit", fit)
    monkeypatch.setattr(Pipeline, "predict", predict)
    return seen


# --- Pas de fuite : split avant fit -------------------------------------------------


def test_fit_only_sees_train_rows(config: dict, spy_pipeline: dict) -> None:
    dataset = make_dataset()

    train(dataset, config)

    train_rows = set(spy_pipeline["fit_x"].index)
    test_rows = set(spy_pipeline["predict_x"].index)
    assert train_rows.isdisjoint(test_rows)
    assert train_rows | test_rows == set(dataset.index)
    assert len(test_rows) == round(len(dataset) * config["data"]["test_size"])


def test_split_is_stratified(config: dict, spy_pipeline: dict) -> None:
    dataset = make_dataset(n_phishing=20, n_legit=40)

    train(dataset, config)

    fit_y = spy_pipeline["fit_y"]
    assert (fit_y == PHISHING_LABEL).mean() == pytest.approx(1 / 3, abs=0.03)


def test_model_uses_only_url_features(config: dict, spy_pipeline: dict) -> None:
    """Les colonnes du CSV autres que l'URL (dont le label) n'entrent pas dans le modèle."""
    dataset = make_dataset()
    dataset["URLSimilarityIndex"] = dataset["label"] * 100  # colonne qui « trahit » le label

    model, _ = train(dataset, config)

    assert list(spy_pipeline["fit_x"].columns) == FEATURE_NAMES
    assert model.feature_names_in_.tolist() == FEATURE_NAMES


# --- Reproductibilité et config -----------------------------------------------------


def test_same_config_gives_same_model_and_metrics(config: dict) -> None:
    dataset = make_dataset()

    model_a, metrics_a = train(dataset, config)
    model_b, metrics_b = train(dataset, config)

    assert metrics_a == metrics_b
    np.testing.assert_array_equal(
        model_a.named_steps["classifier"].coef_, model_b.named_steps["classifier"].coef_
    )


def test_random_state_controls_the_split(config: dict, spy_pipeline: dict) -> None:
    dataset = make_dataset()

    train(dataset, config)
    first_split = set(spy_pipeline["predict_x"].index)
    config["data"]["random_state"] = config["data"]["random_state"] + 1
    train(dataset, config)

    assert set(spy_pipeline["predict_x"].index) != first_split


def test_model_params_come_from_config(config: dict) -> None:
    config["model"]["params"] = {"C": 0.25, "max_iter": 500}

    model, _ = train(make_dataset(), config)

    classifier = model.named_steps["classifier"]
    assert classifier.C == 0.25
    assert classifier.max_iter == 500
    assert classifier.random_state == config["data"]["random_state"]


# --- Choix du modèle (TICKET-58) -------------------------------------------------------


def test_config_du_projet_utilise_le_gradient_boosting_retenu() -> None:
    model_config = load_config()["model"]

    classifier = build_classifier(model_config, random_state=42)

    assert isinstance(classifier, HistGradientBoostingClassifier)
    assert classifier.get_params()["max_iter"] == model_config["params"]["max_iter"]
    assert classifier.random_state == 42


def test_gradient_boosting_entraine_avec_les_parametres_de_la_config(config: dict) -> None:
    config["model"] = {
        "name": "hist_gradient_boosting",
        "params": {"max_iter": 20, "min_samples_leaf": 2},
    }

    model, metrics = train(make_dataset(), config)

    classifier = model.named_steps["classifier"]
    assert isinstance(classifier, HistGradientBoostingClassifier)
    assert classifier.max_iter == 20
    assert classifier.random_state == config["data"]["random_state"]
    assert model.feature_names_in_.tolist() == FEATURE_NAMES
    assert set(metrics) == {"accuracy", "f1", "precision", "recall"}


def test_params_absents_acceptes() -> None:
    classifier = build_classifier({"name": "logistic_regression"}, random_state=0)

    assert classifier.random_state == 0


@pytest.mark.parametrize("name", sorted(CLASSIFIERS))
def test_chaque_modele_propose_se_recharge_depuis_mlflow(name: str, config: dict, tmp_path) -> None:
    """Revue #56 : un modèle proposé dans config.yaml doit pouvoir être enregistré puis
    rechargé par MLflow (format skops), comme le font register.py et l'API."""
    import mlflow.sklearn

    config["model"] = {"name": name, "params": {}}
    if name == "hist_gradient_boosting":
        config["model"]["params"] = {"max_iter": 20, "min_samples_leaf": 2}
    model, _ = train(make_dataset(), config)

    path = tmp_path / "model"
    mlflow.sklearn.save_model(
        model,
        str(path),
        skops_trusted_types=SKOPS_TRUSTED_TYPES,
        pip_requirements=["scikit-learn"],  # évite l'inférence des dépendances, lente
    )
    reloaded = mlflow.sklearn.load_model(str(path))

    assert type(reloaded.named_steps["classifier"]) is CLASSIFIERS[name]
    x = pd.DataFrame(
        [compute_features("http://paypa1-secure-login.com/verify")], columns=FEATURE_NAMES
    )
    np.testing.assert_allclose(reloaded.predict_proba(x), model.predict_proba(x))


def test_modele_inconnu_refuse_avec_la_liste_des_choix() -> None:
    with pytest.raises(ValueError, match="hist_gradient_boosting"):
        build_classifier({"name": "xgboost", "params": {}}, random_state=0)


# --- Labels invalides ---------------------------------------------------------------


@pytest.mark.parametrize(
    "labels",
    [
        [0] * 30 + [1] * 29 + [None],  # label manquant
        [1] * 60,  # une seule classe
        [0] * 30 + [2] * 30,  # label hors {0, 1}
    ],
    ids=["label-manquant", "une-seule-classe", "label-inconnu"],
)
def test_invalid_labels_are_rejected(config: dict, labels: list) -> None:
    dataset = make_dataset()
    dataset["label"] = labels

    # Rejeté par train() ou, en amont, par le DataValidator : seul compte le refus,
    # pas la formulation exacte du message.
    with pytest.raises(ValueError, match="(?i)label"):
        train(dataset, config)


# --- Métriques : la classe positive est phishing (0) --------------------------------


def test_metrics_treat_phishing_as_positive_class(
    config: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un modèle qui répond toujours « phishing » a un rappel de 1 et une précision de 0.5."""
    monkeypatch.setattr(Pipeline, "predict", lambda self, x: np.full(len(x), PHISHING_LABEL))

    _, metrics = train(make_dataset(), config)

    assert metrics["recall"] == 1.0
    assert metrics["precision"] == pytest.approx(0.5)
    assert metrics["f1"] == pytest.approx(2 / 3)
    assert metrics["accuracy"] == pytest.approx(0.5)
