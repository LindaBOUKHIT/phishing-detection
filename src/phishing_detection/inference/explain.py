"""Explications des prédictions (TICKET-72, TICKET-95) : quelles features ont le plus pesé.

Deux méthodes, qui donnent toutes deux une contribution par feature (> 0 : pousse vers phishing) :

- **Modèle linéaire** (régression logistique, avec ou sans ``StandardScaler``) : contribution
  exacte ``coefficient × valeur transformée``. Avec un ``StandardScaler``, la valeur transformée
  vaut 0 pour l'URL moyenne du train : la contribution mesure l'écart à cette URL moyenne.
- **Tout autre modèle** (gradient boosting, forêt aléatoire…) : on remplace une feature à la fois
  par sa valeur de référence (médiane du train, enregistrée dans le modèle à l'entraînement par
  :func:`attach_reference`) et on mesure de combien la probabilité de phishing change
  (en log-odds, pour rester lisible quand la proba est proche de 0 ou de 1).

On garde les features qui poussent le plus vers le verdict rendu (phishing ou légitime) et on
les traduit en phrases lisibles. Sans coefficients ni référence (ex. ``DummyClassifier``, ancien
modèle), la liste est vide : la prédiction n'est jamais bloquée.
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
# Attribut posé sur le modèle entraîné : {feature: médiane du train}. Il est sérialisé avec le
# modèle dans MLflow, donc l'API le retrouve au chargement du @champion.
REFERENCE_ATTRIBUTE = "feature_reference_"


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


def attach_reference(model: Any, x_train: pd.DataFrame) -> None:
    """Garde dans ``model`` la médiane du train de chaque feature (référence des explications)."""
    medians = x_train[FEATURE_NAMES].median()
    setattr(model, REFERENCE_ATTRIBUTE, {name: float(medians[name]) for name in FEATURE_NAMES})


def _linear_contributions(model: Any, features: pd.DataFrame) -> pd.DataFrame | None:
    """Contributions exactes d'un modèle linéaire binaire, ou ``None`` si ce n'en est pas un."""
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


def _reference(model: Any, columns: list[str]) -> np.ndarray | None:
    """Valeurs de référence enregistrées dans le modèle, dans l'ordre de ``columns``."""
    reference = getattr(model, REFERENCE_ATTRIBUTE, None)
    if not isinstance(reference, dict) or not set(columns) <= set(reference):
        return None
    try:
        values = np.array([reference[name] for name in columns], dtype=float)
    except (TypeError, ValueError):
        return None
    return values if np.isfinite(values).all() else None


def _replacement_contributions(model: Any, features: pd.DataFrame) -> pd.DataFrame | None:
    """Contributions de n'importe quel classifieur à ``predict_proba``, feature par feature.

    Ligne 0 : l'URL telle quelle ; ligne i + 1 : la même URL où la feature i prend sa valeur de
    référence. Contribution = log-odds de phishing de l'URL − log-odds avec la feature
    « neutralisée » (> 0 : la vraie valeur de la feature pousse vers phishing).
    Une seule prédiction groupée par appel, donc le coût reste faible.
    """
    columns = list(features.columns)
    reference = _reference(model, columns)
    classes = getattr(model, "classes_", None)
    if reference is None or classes is None:
        return None
    try:
        classes = list(classes)
    except TypeError:
        return None
    if len(classes) != 2 or PHISHING_LABEL not in classes:
        return None

    values = features.to_numpy(dtype=float)[0]
    rows = np.tile(values, (len(columns) + 1, 1))
    rows[np.arange(1, len(columns) + 1), np.arange(len(columns))] = reference
    try:
        proba = np.asarray(model.predict_proba(pd.DataFrame(rows, columns=columns)), dtype=float)
    except Exception:  # explication en option : ne jamais faire échouer /predict
        return None
    # En log-odds plutôt qu'en probabilité : près de 0 ou 1, la proba sature et des écarts réels
    # (0,9990 → 0,9999) y paraîtraient nuls.
    phishing = np.clip(proba[:, classes.index(PHISHING_LABEL)], 1e-9, 1 - 1e-9)
    log_odds = np.log(phishing / (1 - phishing))
    return pd.DataFrame(
        # « transformed » : écart à la référence, son signe dit si la valeur est élevée ou faible.
        {"contribution": log_odds[0] - log_odds[1:], "transformed": values - reference},
        index=columns,
    )


def feature_contributions(model: Any, features: pd.DataFrame) -> pd.DataFrame | None:
    """Contribution de chaque feature au score phishing, pour une seule URL.

    Renvoie un DataFrame indexé par feature avec ``contribution`` (> 0 : pousse vers phishing)
    et ``transformed`` (> 0 : valeur au-dessus de l'URL de référence), ou ``None`` si le modèle
    ne peut pas être expliqué.
    """
    linear = _linear_contributions(model, features)
    if linear is not None:
        return linear
    return _replacement_contributions(model, features)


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
