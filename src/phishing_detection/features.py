"""Version 0 des features calculées uniquement depuis le texte d'une URL."""

from __future__ import annotations

FEATURE_NAMES: list[str] = ["url_length", "num_dots", "is_https"]


def compute_features(url: str) -> dict[str, float]:
    """Calcule les trois features C2 sans accès réseau ni normalisation."""
    return {
        "url_length": len(url),
        "num_dots": url.count("."),
        "is_https": int(url.startswith("https://")),
    }
