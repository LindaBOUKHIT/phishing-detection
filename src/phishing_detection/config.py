"""Lecture de config.yaml (contrat C3)."""

import os
from pathlib import Path
from typing import Any

import yaml

# config.yaml est à la racine du repo : src/phishing_detection/config.py -> ../../
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.yaml"

REQUIRED_SECTIONS = (
    "data",
    "validation",
    "cleaning",
    "model",
    "threshold",
    "mlflow",
    "inference",
    "monitoring",
)


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Charge config.yaml et vérifie que toutes les sections du contrat C3 sont là.

    Ordre de recherche du fichier : argument `path`, puis variable d'environnement
    CONFIG_PATH (utile dans Docker), puis config.yaml à la racine du repo.
    """
    config_path = Path(path or os.getenv("CONFIG_PATH") or DEFAULT_CONFIG_PATH)

    if not config_path.exists():
        raise FileNotFoundError(f"Fichier de configuration introuvable : {config_path}")

    with config_path.open(encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    missing = [section for section in REQUIRED_SECTIONS if section not in config]
    if missing:
        raise ValueError(f"Sections manquantes dans {config_path} : {', '.join(missing)}")

    return config
