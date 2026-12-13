"""TICKET-61 : enregistrement MLflow et promotion @champion de bout en bout.

On utilise un vrai MLflow local et temporaire (SQLite + dossier d'artefacts dans tmp_path).
Seul le chargement S3 est remplacé par un petit jeu de données simulé.
"""

import copy

import mlflow
import mlflow.sklearn
import pandas as pd
import pytest
from mlflow.tracking import MlflowClient
from sklearn.dummy import DummyClassifier

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES, FEATURE_VERSION, compute_features
from phishing_detection.training import register as register_module
from phishing_detection.training.register import register

DATA_HASH = "a" * 64


def _dataset() -> pd.DataFrame:
    """20 URLs de phishing (label 0) et 20 légitimes (label 1), faciles à séparer."""
    phishing = [
        f"http://secure-login{i}.account-verify.example{i}.info/update/confirm?id={i}{i}{i}"
        for i in range(20)
    ]
    legitimate = [f"https://site{i}.fr" for i in range(20)]
    return pd.DataFrame({"URL": phishing + legitimate, "label": [0] * 20 + [1] * 20})


@pytest.fixture
def config(request) -> dict:
    """Config du projet ; un nom de modèle propre à chaque test (base MLflow partagée).

    Régression logistique : ces tests portent sur le registre et la promotion, et elle sépare
    parfaitement le petit jeu simulé (le gradient boosting de config.yaml a son propre test).
    """
    config = copy.deepcopy(load_config())
    config["mlflow"]["registered_model"] = f"test-{request.node.name}"
    config["model"] = {"name": "logistic_regression", "params": {}}
    return config


@pytest.fixture(scope="module")
def mlflow_dir(tmp_path_factory):
    """Une seule base MLflow pour le module : sa création (migrations SQLite) est lente."""
    directory = tmp_path_factory.mktemp("mlflow")
    uri = f"sqlite:///{(directory / 'mlflow.db').as_posix()}"
    MlflowClient(tracking_uri=uri).search_experiments()  # crée le schéma une fois
    return directory, uri


@pytest.fixture
def mlflow_local(mlflow_dir, monkeypatch):
    """MLflow temporaire ; les artefacts vont dans le dossier de la base (répertoire courant)."""
    directory, uri = mlflow_dir
    previous_uri = mlflow.get_tracking_uri()
    monkeypatch.chdir(directory)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setattr(register_module, "load_data_config", lambda **_: object())
    monkeypatch.setattr(register_module, "get_s3_client", lambda _config: object())
    monkeypatch.setattr(register_module, "load_dataset", lambda *_args: _dataset())
    monkeypatch.setattr(register_module, "get_dataset_hash", lambda *_args: DATA_HASH)
    # Le test tourne hors du dépôt git : on fixe le commit, pour register.py seulement.
    monkeypatch.setattr(register_module, "check_output", lambda *_a, **_k: "abc123\n")
    # Accélère log_model : sous Windows, MLflow lance un sous-processus (~20 s) pour deviner
    # les dépendances du modèle. Sans effet sur ce qui est testé (registre et promotion).
    monkeypatch.setattr(mlflow.models, "infer_pip_requirements", lambda *_a, **_k: ["scikit-learn"])
    mlflow.set_tracking_uri(uri)
    yield MlflowClient(tracking_uri=uri)
    mlflow.set_tracking_uri(previous_uri)


def _alias_version(client: MlflowClient, config: dict, role: str = "champion") -> str | None:
    """Version portant l'alias @champion (role="champion") ou @challenger."""
    name = config["mlflow"]["registered_model"]
    alias = config["mlflow"][f"{role}_alias"]
    version = client.get_registered_model(name).aliases.get(alias)
    return None if version is None else str(version)


def test_premier_modele_enregistre_et_promu(mlflow_local, config):
    version, promoted = register(config)

    assert (version, promoted) == ("1", True)
    assert _alias_version(mlflow_local, config) == "1"


def test_run_trace_metriques_et_tags_de_reproductibilite(mlflow_local, config):
    register(config)

    name = config["mlflow"]["registered_model"]
    run = mlflow_local.get_run(mlflow_local.get_model_version(name, "1").run_id)
    assert {"accuracy", "f1", "precision", "recall"} <= set(run.data.metrics)
    assert run.data.tags["data_hash"] == DATA_HASH
    assert run.data.tags["git_commit"] == "abc123"
    assert len(run.data.tags["config_hash"]) == 64
    assert run.data.tags["feature_version"] == FEATURE_VERSION
    assert run.data.tags["comparison_status"] == "no_champion"
    assert run.data.tags["promotion_decision"] == config["mlflow"]["champion_alias"]


def test_champion_rechargeable_comme_le_fait_l_api(mlflow_local, config):
    register(config)

    name = config["mlflow"]["registered_model"]
    alias = config["mlflow"]["champion_alias"]
    model = mlflow.sklearn.load_model(f"models:/{name}@{alias}")
    features = pd.DataFrame(
        [compute_features("http://paypa1-secure-login.com/verify")], columns=FEATURE_NAMES
    )
    proba = model.predict_proba(features)
    assert proba.shape == (1, 2)
    assert list(model.classes_) == [0, 1]  # contrat C4 : 0 = phishing


def test_gradient_boosting_enregistre_puis_recharge_comme_le_fait_l_api(mlflow_local, config):
    """TICKET-58 : le modèle retenu (HGB) passe par skops ; sans SKOPS_TRUSTED_TYPES à
    l'enregistrement, mlflow.sklearn.load_model refuserait ses arbres (TreePredictor)."""
    from sklearn.ensemble import HistGradientBoostingClassifier

    config["model"] = copy.deepcopy(load_config()["model"])
    assert config["model"]["name"] == "hist_gradient_boosting"
    config["model"]["params"]["min_samples_leaf"] = 2  # jeu simulé de 40 URLs

    version, promoted = register(config)

    assert (version, promoted) == ("1", True)
    name = config["mlflow"]["registered_model"]
    model = mlflow.sklearn.load_model(f"models:/{name}@{config['mlflow']['champion_alias']}")
    assert isinstance(model.named_steps["classifier"], HistGradientBoostingClassifier)
    features = pd.DataFrame(
        [compute_features("http://paypa1-secure-login.com/verify")], columns=FEATURE_NAMES
    )
    assert model.predict_proba(features).shape == (1, 2)


def test_f1_egal_au_champion_candidat_en_challenger(mlflow_local, config):
    register(config)

    version, promoted = register(config)  # mêmes données, même jeu de test → même F1

    assert (version, promoted) == ("2", False)
    assert _alias_version(mlflow_local, config) == "1"
    assert _alias_version(mlflow_local, config, "challenger") == "2"


def test_seuils_non_atteints_candidat_en_challenger(mlflow_local, config):
    config["threshold"]["min_accuracy"] = 1.01

    version, promoted = register(config)

    assert (version, promoted) == ("1", False)
    assert _alias_version(mlflow_local, config) is None
    assert _alias_version(mlflow_local, config, "challenger") == "1"


def test_champion_factice_sans_metriques_remplace(mlflow_local, config):
    """État de départ du compose : scripts/train_dummy_model.py ne trace aucune métrique."""
    name = config["mlflow"]["registered_model"]
    alias = config["mlflow"]["champion_alias"]
    dummy = DummyClassifier(strategy="most_frequent").fit(
        pd.DataFrame([[0] * len(FEATURE_NAMES)], columns=FEATURE_NAMES), [1]
    )
    mlflow.set_experiment(config["mlflow"]["experiment"])
    with mlflow.start_run():
        info = mlflow.sklearn.log_model(dummy, name="model")
    mlflow.register_model(info.model_uri, name)
    mlflow_local.set_registered_model_alias(name, alias, "1")

    version, promoted = register(config)

    assert (version, promoted) == ("2", True)
    assert _alias_version(mlflow_local, config) == "2"
    run = mlflow_local.get_run(mlflow_local.get_model_version(name, "2").run_id)
    assert run.data.tags["comparison_status"] == "compared"
    assert run.data.metrics["champion_f1"] == 0.0  # le factice ne détecte aucun phishing


def test_sans_tracking_uri_erreur_claire(mlflow_local, config, monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI")

    with pytest.raises(ValueError, match="MLFLOW_TRACKING_URI"):
        register(config)
