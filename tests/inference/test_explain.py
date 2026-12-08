"""Tests unitaires des explications (TICKET-72), avec de vrais petits modèles scikit-learn."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.inference.explain import (
    MAX_EXPLANATIONS,
    MESSAGES,
    REFERENCE_ATTRIBUTE,
    attach_reference,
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


MODELS = {
    "scaler+logreg": lambda: Pipeline(
        [("preprocessor", StandardScaler()), ("classifier", LogisticRegression())]
    ),
    "logreg-seule": lambda: Pipeline([("classifier", LogisticRegression())]),
    "logreg-nue": LogisticRegression,
    # Modèles non linéaires : explications par remplacement (TICKET-95).
    "scaler+gradient-boosting": lambda: Pipeline(
        [
            ("preprocessor", StandardScaler()),
            ("classifier", HistGradientBoostingClassifier(max_iter=100, random_state=0)),
        ]
    ),
    "gradient-boosting": lambda: HistGradientBoostingClassifier(max_iter=100, random_state=0),
    "foret-aleatoire": lambda: RandomForestClassifier(n_estimators=100, random_state=0),
}
LINEAR = {"scaler+logreg", "logreg-seule", "logreg-nue"}


def _synthetic_urls(seed: int = 0) -> tuple[list[str], list[int]]:
    """400 URLs synthétiques bruitées, où plusieurs features comptent sans qu'aucune ne suffise.

    Sur les 12 URLs ci-dessus, un arbre sépare tout avec une seule feature : les autres ne
    pèseraient jamais. Ici, chaque indice (https, tirets, mots piégés, chiffres, extension…)
    se trouve des deux côtés, comme dans les vraies données.
    """
    rng = np.random.default_rng(seed)
    traps = ["login", "verify", "account", "secure", "update", "signin", "confirm"]
    plain = ["about", "docs", "news", "fr", "blog", "help", "shop"]
    names = ["paypal", "apple", "google", "github", "lemonde", "amazon", "wikipedia", "python"]

    def url(phishing: bool) -> str:
        p = 0.75 if phishing else 0.25  # probabilité de chaque indice suspect
        scheme = "http" if rng.random() < (0.5 if phishing else 0.15) else "https"
        host = str(rng.choice(names))
        if rng.random() < p:
            host += f"-{rng.choice(traps)}"
        if rng.random() < p * 0.6:
            host += str(rng.integers(1, 999))
        if rng.random() < p * 0.7:
            host = f"{rng.choice(traps + plain)}.{host}"
        tld = rng.choice(["xyz", "info", "ru", "win"] if rng.random() < p else ["com", "org", "fr"])
        words = traps if rng.random() < p else plain
        path = "/".join(rng.choice(words, size=rng.integers(0, 4)))
        query = f"?id={rng.integers(10, 99999)}" if rng.random() < p * 0.8 else ""
        return f"{scheme}://{host}.{tld}/{path}{query}"

    labels = [0] * 200 + [1] * 200
    return [url(label == 0) for label in labels], labels


def _train(model, reference: bool = True, linear: bool = True):
    """Entraîne comme train.py : ``reference`` pose la médiane du train dans le modèle.

    Les modèles linéaires gardent les 12 URLs ; les autres apprennent sur le jeu synthétique.
    """
    if linear:
        urls = PHISHING_URLS + LEGITIMATE_URLS
        y = [0] * len(PHISHING_URLS) + [1] * len(LEGITIMATE_URLS)  # 0 = phishing (C4)
    else:
        urls, y = _synthetic_urls()
    x = _frame(urls)
    model.fit(x, y)
    if reference:
        attach_reference(model, x)
    return model


def _make(name: str, reference: bool = True):
    return _train(MODELS[name](), reference=reference, linear=name in LINEAR)


@pytest.fixture(params=list(MODELS), ids=list(MODELS))
def model(request):
    return _make(request.param)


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
    model = _make("scaler+logreg")
    mean = model.named_steps["preprocessor"].mean_
    features = dict(zip(FEATURE_NAMES, mean, strict=True))

    assert explain_prediction(model, features, "phishing") == []
    assert explain_prediction(model, features, "legitimate") == []


# --- Modèles non linéaires : remplacement par la référence (TICKET-95) -------------------


def test_reference_url_has_nothing_to_explain():
    """Une URL dont chaque feature vaut la référence ne s'écarte de rien : aucune explication."""
    model = _make("gradient-boosting")
    features = dict(getattr(model, REFERENCE_ATTRIBUTE))

    assert explain_prediction(model, features, "phishing") == []
    assert explain_prediction(model, features, "legitimate") == []


def _log_odds(model, frame: pd.DataFrame) -> float:
    p = float(model.predict_proba(frame)[0][list(model.classes_).index(0)])
    return float(np.log(p / (1 - p)))


def test_replacement_contribution_is_the_log_odds_change():
    """Contribution = log-odds de phishing − log-odds avec cette feature à la référence."""
    model = _make("gradient-boosting")
    frame = _frame([PHISHING_URLS[0]])
    reference = getattr(model, REFERENCE_ATTRIBUTE)

    contributions = feature_contributions(model, frame)

    for name in FEATURE_NAMES:
        neutral = frame.copy()
        neutral[name] = reference[name]
        expected = _log_odds(model, frame) - _log_odds(model, neutral)
        assert contributions.at[name, "contribution"] == pytest.approx(expected)
        assert contributions.at[name, "transformed"] == pytest.approx(
            frame.at[0, name] - reference[name]
        )


def test_messages_follow_the_side_of_the_reference():
    """« Élevée » / « faible » se lisent par rapport à la référence du train."""
    model = _make("gradient-boosting")
    features = compute_features(PHISHING_URLS[0])
    reference = getattr(model, REFERENCE_ATTRIBUTE)

    for item in explain_prediction(model, features, "phishing"):
        name = item["feature"]
        high = features[name] > reference[name]
        assert item["message"] == describe(name, features[name], high=high)


def test_non_linear_model_without_reference_has_no_explanations():
    """Un modèle entraîné avant TICKET-95 n'a pas de référence : liste vide, pas d'erreur."""
    model = _make("gradient-boosting", reference=False)

    assert explain_prediction(model, compute_features(PHISHING_URLS[0]), "phishing") == []


@pytest.mark.parametrize(
    "reference",
    [{"url_length": 10.0}, "pas un dict", {name: "x" for name in FEATURE_NAMES}],
    ids=["incomplete", "mauvais-type", "non-numerique"],
)
def test_unusable_reference_has_no_explanations(reference):
    model = _make("gradient-boosting", reference=False)
    setattr(model, REFERENCE_ATTRIBUTE, reference)

    assert explain_prediction(model, compute_features(PHISHING_URLS[0]), "phishing") == []


def test_reference_survives_serialization():
    """La référence part avec le modèle dans MLflow (pickle) : l'API la retrouve au chargement."""
    import pickle

    model = _make("scaler+gradient-boosting")
    restored = pickle.loads(pickle.dumps(model))

    assert getattr(restored, REFERENCE_ATTRIBUTE) == getattr(model, REFERENCE_ATTRIBUTE)
    features = compute_features(PHISHING_URLS[0])
    assert explain_prediction(restored, features, "phishing") == explain_prediction(
        model, features, "phishing"
    )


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
