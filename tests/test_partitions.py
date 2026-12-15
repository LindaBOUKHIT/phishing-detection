"""TICKET-61 : découpage du dataset v1 (TICKET-53, #28) sans fuite entre partitions.

Complète tests/test_training.py et tests/data/test_dataset_v1.py :
- le jeu d'évaluation est exactement la partition validation (le test réservé n'est jamais lu) ;
- le nettoyage ne touche que train, jamais la composition de validation ;
- un même domaine (sous-domaine, casse, port, IDN…) tombe toujours dans le même groupe ;
- les nouvelles sources suivent la partition PhiUSIIL de leur domaine, les nouveaux
  domaines sont répartis de façon stable (hachage) et dans les bonnes proportions.
"""

import copy

import numpy as np
import pandas as pd
import pytest

from phishing_detection.config import load_config
from phishing_detection.data import DatasetValidationError
from phishing_detection.data.rebuild_v1 import TEST_SIZE, assign_splits
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.training.train import fit_with_test_set

ROWS = [
    # URL, label, split
    ("http://login-verify.a-phish.test/update", 0, "train"),
    ("http://secure.b-phish.test/account", 0, "train"),
    ("https://c-legit.test", 1, "train"),
    ("https://d-legit.test/news", 1, "train"),
    ("http://e-phish.test/confirm", 0, "validation"),
    ("https://f-legit.test", 1, "validation"),
    ("https://g-legit.test/about", 1, "validation"),
    ("http://reserved-h.test/login", 0, "test"),
    ("https://reserved-i.test", 1, "test"),
]


def _partitioned(rows=ROWS) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=["URL", "label", "split"])
    frame["source"] = "PhiUSIIL"
    frame["group"] = [f"host:group{i}.test" for i in range(len(frame))]
    return frame[["URL", "label", "source", "group", "split"]]


@pytest.fixture
def config() -> dict:
    return copy.deepcopy(load_config())


# ---------- Entraînement sur un dataset partitionné ----------


def test_evaluation_porte_exactement_sur_la_partition_validation(config):
    dataset = _partitioned()
    validation = dataset[dataset["split"].eq("validation")]

    _, x_holdout, y_holdout = fit_with_test_set(dataset, config)

    expected = pd.DataFrame(
        [compute_features(url) for url in validation["URL"]], columns=FEATURE_NAMES
    )
    pd.testing.assert_frame_equal(x_holdout.reset_index(drop=True), expected)
    assert y_holdout.tolist() == validation["label"].tolist()


def test_nettoyage_applique_a_train_seulement(config):
    """Une URL trop longue est retirée de train, mais reste évaluée en validation."""
    long_suffix = "/" + "x" * 80
    rows = [list(row) for row in ROWS]
    rows[0][0] += long_suffix  # train → doit disparaître
    rows[5][0] += long_suffix  # validation → doit rester
    config["cleaning"]["max_url_length"] = 60

    model, x_holdout, y_holdout = fit_with_test_set(_partitioned(rows), config)

    train_rows = sum(1 for row in rows if row[2] == "train")
    assert model.named_steps["preprocessor"].n_samples_seen_ == train_rows - 1
    assert len(x_holdout) == len(y_holdout) == 3


def test_train_vide_d_un_label_apres_nettoyage_refuse(config):
    rows = [list(row) for row in ROWS]
    for row in rows:
        if row[2] == "train" and row[1] == 0:
            row[0] += "/" + "x" * 80  # tout le phishing de train est trop long
    config["cleaning"]["max_url_length"] = 60

    with pytest.raises(DatasetValidationError, match="après nettoyage"):
        fit_with_test_set(_partitioned(rows), config)


def _without(column):
    return lambda frame: frame.drop(columns=column)


def _set(column, index, value):
    def change(frame):
        frame = frame.copy()
        if frame[column].dtype != np.int64 or not isinstance(value, int):
            frame[column] = frame[column].astype(object)  # autorise None, 3, " "…
        frame.loc[index, column] = value
        return frame

    return change


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_without("source"), "obligatoires"),
        (_without("group"), "obligatoires"),
        (_set("group", 0, "   "), "group"),
        (_set("split", 0, None), "split"),
        (_set("source", 0, 3), "source"),
        (_set("split", 7, "holdout"), "Partitions invalides"),
        (_set("label", 4, 1), "deux labels"),  # validation sans phishing
    ],
    ids=[
        "source-absente",
        "group-absente",
        "group-vide",
        "split-manquant",
        "source-non-texte",
        "partition-inconnue",
        "validation-un-seul-label",
    ],
)
def test_structure_de_partition_invalide_refusee(config, change, message):
    with pytest.raises(DatasetValidationError, match=message):
        fit_with_test_set(change(_partitioned()), config)


# ---------- Regroupement par domaine (règle figée du notebook 03) ----------


@pytest.fixture
def group_key():
    pytest.importorskip("tldextract")
    from phishing_detection.data.rebuild_v1 import group_key

    return group_key


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "https://login.example.com/verify",
        "HTTP://WWW.EXAMPLE.COM:8443/a?b=c",
        "example.com/sans-schema",
        "//mail.example.com/",
        "https://secure.accounts.example.com./",
    ],
)
def test_variantes_d_un_domaine_meme_groupe(group_key, url):
    assert group_key(url) == "host:example.com"


def test_domaine_idn_et_punycode_meme_groupe(group_key):
    assert group_key("https://bücher.de/livres") == group_key("https://www.xn--bcher-kva.de")


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("https://example.com", "https://example.org"),
        ("https://paypal.com", "https://paypal.com.secure-account-update.info"),
        ("https://shop.example.co.uk", "https://shop.other.co.uk"),
    ],
)
def test_domaines_differents_groupes_differents(group_key, first, second):
    assert group_key(first) != group_key(second)


# ---------- Attribution des partitions ----------


def test_nouvelles_sources_suivent_la_partition_phiusiil_du_domaine(group_key):
    """Aucune fuite : une URL ISCX/OWS d'un domaine PhiUSIIL rejoint sa partition."""
    phi = pd.DataFrame(
        {"URL": [f"https://www.site{i}.com/home" for i in range(40)], "label": [0, 1] * 20}
    )
    others = pd.DataFrame(
        {
            "URL": [f"http://login.site{i}.com/verify?id={i}" for i in range(40)],
            "label": [0, 1] * 20,
        }
    )
    frame = pd.concat(
        [phi.assign(source="PhiUSIIL"), others.assign(source="ISCX")], ignore_index=True
    )

    result = assign_splits(frame, phi, check_original=False)

    assert result.groupby("group")["split"].nunique().max() == 1
    phi_split = result[result["source"].eq("PhiUSIIL")].set_index("group")["split"]
    # PhiUSIIL garde le découpage GroupShuffleSplit de l'EDA (et non le hachage des
    # nouveaux domaines) : 40 domaines → 20 % test, puis 25 % du reste en validation.
    assert phi_split.value_counts().to_dict() == {"train": 24, "validation": 8, "test": 8}
    other = result[result["source"].eq("ISCX")]
    assert other["split"].tolist() == other["group"].map(phi_split).tolist()


@pytest.fixture
def fake_groups(monkeypatch):
    """Groupe = texte avant « / » : isole la logique d'attribution du PSL."""
    monkeypatch.setattr(
        "phishing_detection.data.rebuild_v1.group_key", lambda url: url.split("/")[0]
    )


def _new_groups(names) -> pd.DataFrame:
    return pd.DataFrame({"URL": [f"{name}/x" for name in names], "label": 0, "source": "OWS"})


def test_nouveau_domaine_partition_stable_quel_que_soit_le_reste(fake_groups):
    phi = pd.DataFrame({"URL": [f"phi{i}/a" for i in range(20)], "label": [0, 1] * 10})
    small = _new_groups(["nouveau"])
    large = _new_groups(["nouveau", *[f"autre{i}" for i in range(200)]])

    split_small = assign_splits(small, phi, check_original=False)["split"].iloc[0]
    split_large = assign_splits(large, phi, check_original=False)["split"].iloc[0]

    assert split_small == split_large


def test_nouveaux_domaines_repartis_selon_test_size(fake_groups):
    phi = pd.DataFrame({"URL": [f"phi{i}/a" for i in range(20)], "label": [0, 1] * 10})
    result = assign_splits(
        _new_groups([f"nouveau{i}" for i in range(4000)]), phi, check_original=False
    )

    shares = result["split"].value_counts(normalize=True)
    np.testing.assert_allclose(shares["test"], TEST_SIZE, atol=0.02)
    np.testing.assert_allclose(shares["validation"], TEST_SIZE, atol=0.02)
    np.testing.assert_allclose(shares["train"], 1 - 2 * TEST_SIZE, atol=0.03)
