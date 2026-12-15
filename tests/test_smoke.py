"""Test de base : vérifie que le paquet et ses sous-paquets s'importent."""

import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "phishing_detection",
        "phishing_detection.training",
        "phishing_detection.inference",
        "phishing_detection.monitoring",
    ],
)
def test_import(module: str) -> None:
    importlib.import_module(module)
