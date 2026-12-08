"""Explications des prédictions (TICKET-72) : quelles features ont le plus pesé.

Pour un modèle linéaire (régression logistique, avec ou sans mise à l'échelle), la contribution
d'une feature au score est ``coefficient × valeur transformée``. Avec un ``StandardScaler``, la
valeur transformée vaut 0 pour une URL « moyenne » du train : la contribution mesure donc
l'écart à cette URL moyenne.

On garde les features qui poussent le plus vers le verdict rendu (phishing ou légitime) et on
les traduit en phrases lisibles. Si le modèle n'a pas de coefficients (ex. ``DummyClassifier``),
il n'y a pas d'explication : la liste est vide, la prédiction n'est jamais bloquée.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline

from phishing_detection.features import FEATURE_NAMES

PHISHING_LABEL = 0  # contrat C4 : 0 = phishing, 1 = légitime
MAX_EXPLANATIONS = 3


def _count(value: float) -> int:
    return int(round(value))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


# Pour chaque feature : (message si la valeur est élevée, message si elle est faible).
# « Élevée » / « faible » = au-dessus / en dessous de l'URL moyenne du train.
Message = Callable[[float], str]
MESSAGES: dict[str, tuple[Message, Message]] = {
    "url_length": (
        lambda v: f"L'URL est longue ({_count(v)} caractères)",
        lambda v: f"L'URL est courte ({_count(v)} caractères)",
    ),
    "num_dots": (
        lambda v: f"L'URL contient beaucoup de points ({_count(v)})",
        lambda v: f"L'URL contient peu de points ({_count(v)})",
    ),
    "is_https": (
        lambda v: "L'URL utilise une connexion sécurisée (HTTPS)",
        lambda v: "L'URL n'utilise pas de connexion sécurisée (HTTPS)",
    ),
    "num_subdomains": (
        lambda v: f"L'adresse empile les sous-domaines ({_count(v)})",
        lambda v: (
            "L'adresse n'a pas de sous-domaine"
            if _count(v) == 0
            else f"L'adresse a peu de sous-domaines ({_count(v)})"
        ),
    ),
    "tld_length": (
        lambda v: f"L'extension du domaine est inhabituellement longue ({_count(v)} lettres)",
        lambda v: (
            "L'adresse n'a pas d'extension de domaine classique (ex. adresse IP)"
            if _count(v) == 0
            else f"L'extension du domaine est courte ({_count(v)} lettres)"
        ),
    ),
    "tld_is_com": (
        lambda v: "Le domaine se termine en .com",
        lambda v: "Le domaine ne se termine pas en .com",
    ),
    "tld_is_two_letters": (
        lambda v: "Le domaine se termine par un code pays (ex. .fr, .ru)",
        lambda v: "Le domaine ne se termine pas par un code pays",
    ),
    "query_length": (
        lambda v: f"L'URL transporte de longs paramètres ({_count(v)} caractères après « ? »)",
        lambda v: (
            "L'URL n'a pas de paramètres"
            if _count(v) == 0
            else f"L'URL a peu de paramètres ({_count(v)} caractères)"
        ),
    ),
    "num_hyphens": (
        lambda v: f"L'URL contient des tirets ({_count(v)}), fréquents dans les faux domaines",
        lambda v: (
            "L'URL ne contient pas de tiret"
            if _count(v) == 0
            else f"L'URL contient peu de tirets ({_count(v)})"
        ),
    ),
    "num_digits": (
        lambda v: f"L'URL contient beaucoup de chiffres ({_count(v)})",
        lambda v: (
            "L'URL ne contient pas de chiffre"
            if _count(v) == 0
            else f"L'URL contient peu de chiffres ({_count(v)})"
        ),
    ),
    "special_char_ratio": (
        lambda v: f"L'URL contient beaucoup de caractères spéciaux ({v:.0%})",
        lambda v: f"L'URL contient peu de caractères spéciaux ({v:.0%})",
    ),
    "url_entropy": (
        lambda v: "L'URL ressemble à une suite de caractères aléatoires",
        lambda v: "L'URL est lisible, peu aléatoire",
    ),
    "num_suspicious_words": (
        lambda v: (
            f"L'URL contient {_plural(_count(v), 'mot')} souvent utilisé"
            f"{'s' if _count(v) > 1 else ''} pour piéger (login, verify, account…)"
        ),
        lambda v: (
            "L'URL ne contient pas de mot typique du phishing (login, verify…)"
            if _count(v) == 0
            else f"L'URL contient peu de mots typiques du phishing ({_count(v)})"
        ),
    ),
}


def describe(feature: str, value: float, high: bool) -> str:
    """Phrase lisible pour une feature, selon que sa valeur est élevée ou faible."""
    if feature in MESSAGES:
        high_message, low_message = MESSAGES[feature]
        return (high_message if high else low_message)(float(value))
    return f"La caractéristique « {feature} » a pesé dans le verdict"


def feature_contributions(model: Any, features: pd.DataFrame) -> pd.DataFrame | None:
    """Contribution de chaque feature au score phishing, pour une seule URL.

    Renvoie un DataFrame indexé par feature avec ``contribution`` (> 0 : pousse vers phishing)
    et ``transformed`` (valeur vue par le classifieur), ou ``None`` si le modèle n'est pas
    linéaire binaire.
    """
    estimator = model.steps[-1][1] if isinstance(model, Pipeline) else model
    coef = getattr(estimator, "coef_", None)
    classes = getattr(estimator, "classes_", None)
    if coef is None or classes is None:
        return None
    try:
        coef = np.asarray(coef, dtype=float)
        classes = list(classes)
    except (TypeError, ValueError):
        return None
    if coef.ndim != 2 or coef.shape[0] != 1 or len(classes) != 2:
        return None
    if PHISHING_LABEL not in classes:
        return None

    transformed = features
    if isinstance(model, Pipeline) and len(model.steps) > 1:
        transformed = model[:-1].transform(features)
    values = np.asarray(transformed, dtype=float)[0]
    if values.shape[0] != coef.shape[1]:
        return None

    # Un coefficient positif pousse vers classes_[1].
    sign = 1.0 if classes[1] == PHISHING_LABEL else -1.0
    return pd.DataFrame(
        {"contribution": sign * coef[0] * values, "transformed": values},
        index=list(features.columns),
    )


def explain_prediction(model: Any, features: dict[str, float], label: str) -> list[dict[str, str]]:
    """Jusqu'à 3 explications ``{feature, message}`` pour le verdict ``label`` (contrat C5)."""
    frame = pd.DataFrame([features], columns=FEATURE_NAMES)
    contributions = feature_contributions(model, frame)
    if contributions is None:
        return []

    toward_verdict = contributions["contribution"]
    if label != "phishing":
        toward_verdict = -toward_verdict
    top = toward_verdict[toward_verdict > 0].sort_values(ascending=False).head(MAX_EXPLANATIONS)

    return [
        {
            "feature": name,
            "message": describe(
                name, features[name], high=bool(contributions.at[name, "transformed"] > 0)
            ),
        }
        for name in top.index
    ]
