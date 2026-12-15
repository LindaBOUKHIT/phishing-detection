"""Tests du loader de configuration (contrat C3)."""

import pytest

from phishing_detection.config import REQUIRED_SECTIONS, load_config


def test_le_vrai_config_yaml_se_charge():
    config = load_config()
    for section in REQUIRED_SECTIONS:
        assert section in config


def test_les_seuils_sont_entre_0_et_1():
    config = load_config()
    assert 0 < config["data"]["test_size"] < 1
    assert 0 <= config["threshold"]["min_accuracy"] <= 1
    assert 0 <= config["threshold"]["min_f1"] <= 1
    assert 0 <= config["inference"]["phishing_threshold"] <= 1
    assert 0 <= config["monitoring"]["drift_threshold"] <= 1


def test_config_path_dans_l_environnement(tmp_path, monkeypatch):
    fichier = tmp_path / "autre.yaml"
    fichier.write_text(
        "\n".join(f"{section}: {{}}" for section in REQUIRED_SECTIONS),
        encoding="utf-8",
    )
    monkeypatch.setenv("CONFIG_PATH", str(fichier))
    assert load_config()["model"] == {}


def test_fichier_introuvable(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "absent.yaml")


def test_section_manquante(tmp_path):
    fichier = tmp_path / "incomplet.yaml"
    fichier.write_text("data: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Sections manquantes"):
        load_config(fichier)
