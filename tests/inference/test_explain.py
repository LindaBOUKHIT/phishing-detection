"""Tests unitaires des explications (TICKET-72), avec de vrais petits modèles scikit-learn."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.inference.explain import (
    MAX_EXPLANATIONS,
    MESSAGES,
    describe,
    explain_prediction,
    feature_contributions,
)

PHISHING_URLS = [
    "http://paypa1-secure-login.com/verify",
    "http://192.168.10.4/bank/login.php?session=88213",
    "http://secure-update-account.info/signin?id=88213&token=a8f3",
    "http://apple-id-confirm.verify-user.xyz/login",
    "http://login.microsoftonline.account-check.ru/auth?r=1",
    "http://free-gift-cards-2024.win/claim?user=9931",
]
LEGITIMATE_URLS = [
    "https://www.google.com",
    "https://www.wikipedia.org",
    "https://github.com",
    "https://www.lemonde.fr",
    "https://www.amazon.fr",
    "https://www.service-public.fr",
]


def _frame(urls: list[str]) -> pd.DataFrame:
    return pd.DataFrame([compute_features(url) for url in urls], columns=FEATURE_NAMES)


def _train(model):
    x = _frame(PHISHING_URLS + LEGITIMATE_URLS)
    y = [0] * len(PHISHING_URLS) + [1] * len(LEGITIMATE_URLS)  # 0 = phishing (C4)
    return model.fit(x, y)


MODELS = {
    "scaler+logreg": lambda: Pipeline(
        [("preprocessor", StandardScaler()), ("classifier", LogisticRegression())]
    ),
    "logreg-seule": lambda: Pipeline([("classifier", LogisticRegression())]),
    "logreg-nue": LogisticRegression,
}


@pytest.fixture(params=list(MODELS), ids=list(MODELS))
def model(request):
    return _train(MODELS[request.param]())


def _phishing_proba(model, url: str) -> float:
    proba = model.predict_proba(_frame([url]))[0]
    return float(proba[list(model.classes_).index(0)])


# --- Format et sens des explications ---------------------------------------------------


@pytest.mark.parametrize("url", [PHISHING_URLS[0], LEGITIMATE_URLS[0]])
def test_explanations_follow_contract_c5(model, url):
    label = "phishing" if _phishing_proba(model, url) >= 0.5 else "legitimate"

    explanations = explain_prediction(model, compute_features(url), label)

    assert 1 <= len(explanations) <= MAX_EXPLANATIONS
    for item in explanations:
        assert set(item) == {"feature", "message"}
        assert item["feature"] in FEATURE_NAMES
        assert isinstance(item["message"], str) and item["message"]
    assert len({item["feature"] for item in explanations}) == len(explanations)


@pytest.mark.parametrize(
    ("url", "label", "sign"),
    [(PHISHING_URLS[0], "phishing", 1), (LEGITIMATE_URLS[0], "legitimate", -1)],
)
def test_explanations_push_toward_the_verdict_strongest_first(model, url, label, sign):
    features = compute_features(url)
    contributions = feature_contributions(model, _frame([url]))["contribution"]

    explanations = explain_prediction(model, features, label)

    pushes = [sign * contributions[item["feature"]] for item in explanations]
    assert all(push > 0 for push in pushes)
    assert pushes == sorted(pushes, reverse=True)


def test_average_url_has_nothing_to_explain():
    """Avec un StandardScaler, une URL égale à la moyenne du train ne pèse dans aucun sens."""
    model = _train(MODELS["scaler+logreg"]())
    mean = model.named_steps["preprocessor"].mean_
    features = dict(zip(FEATURE_NAMES, mean, strict=True))

    assert explain_prediction(model, features, "phishing") == []
    assert explain_prediction(model, features, "legitimate") == []


# --- Sens du coefficient selon l'ordre des classes ---------------------------------------


def _fake_linear(classes: list[int]) -> SimpleNamespace:
    coef = np.zeros((1, len(FEATURE_NAMES)))
    coef[0, FEATURE_NAMES.index("url_length")] = 1.0  # pousse vers classes[1]
    return SimpleNamespace(coef_=coef, classes_=np.array(classes))


@pytest.mark.parametrize(
    ("classes", "explained_label"), [([1, 0], "phishing"), ([0, 1], "legitimate")]
)
def test_sign_depends_on_class_order(classes, explained_label):
    features = compute_features("http://example.com/" + "a" * 80)
    other = "legitimate" if explained_label == "phishing" else "phishing"

    explanations = explain_prediction(_fake_linear(classes), features, explained_label)

    assert [item["feature"] for item in explanations] == ["url_length"]
    assert explain_prediction(_fake_linear(classes), features, other) == []


# --- Modèles sans coefficients : pas d'explication, pas d'erreur -----------------------


def test_dummy_model_has_no_explanations():
    model = _train(DummyClassifier(strategy="most_frequent"))

    assert explain_prediction(model, compute_features(PHISHING_URLS[0]), "phishing") == []


def test_unusable_model_has_no_explanations():
    assert explain_prediction(MagicMock(), compute_features("https://a.com"), "phishing") == []


# --- Phrases lisibles -------------------------------------------------------------------


def test_every_feature_has_a_readable_message():
    assert set(FEATURE_NAMES) <= set(MESSAGES)
    for name in FEATURE_NAMES:
        for high in (True, False):
            for value in (0, 1, 3):
                message = describe(name, value, high)
                assert message and name not in message  # pas de nom technique


@pytest.mark.parametrize(
    ("feature", "value", "high", "expected"),
    [
        ("is_https", 0, False, "L'URL n'utilise pas de connexion sécurisée (HTTPS)"),
        ("is_https", 1, True, "L'URL utilise une connexion sécurisée (HTTPS)"),
        ("url_length", 142, True, "L'URL est longue (142 caractères)"),
        ("num_dots", 5, True, "L'URL contient beaucoup de points (5)"),
    ],
)
def test_describe_examples(feature, value, high, expected):
    assert describe(feature, value, high) == expected


def test_unknown_feature_gets_a_generic_message():
    assert describe("nouvelle_feature", 2.0, True) == (
        "La caractéristique « nouvelle_feature » a pesé dans le verdict"
    )
