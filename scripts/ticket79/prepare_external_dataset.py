import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import tldextract

from phishing_detection.data.privacy import detect_sensitive_patterns

ROOT = Path("data/ticket79/processed")

SEED = 42

PHISHING = ROOT / "phishing_candidates.csv.gz"
LEGITIMATE = ROOT / "legitimate_candidates_v2.csv.gz"

REFERENCE = Path(os.environ["PHISHING_DATASET_PATH"])


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


assert sha256(PHISHING) == "c6ca46f390a0b875e2482f8e5cce8c7a29b41478ed7c8871d501984496463ee7"

assert sha256(LEGITIMATE) == "be46f6a5af00dc10dfc1d428a52de1f3294e2d9fcf150a556df94af4baa9d21d"

assert sha256(REFERENCE) == "41683bbdac48fe7c131a42d73fdc7272c75c82cb51bc7566180945a8532b3eae"

print("=== INTEGRITE DES SOURCES ===")
print("SHA256 phishing : OK")
print("SHA256 legitimate : OK")
print("SHA256 reference : OK")

phishing = pd.read_csv(PHISHING)
legitimate = pd.read_csv(LEGITIMATE)
reference = pd.read_csv(REFERENCE)

assert len(phishing) == 1902
assert len(legitimate) == 1902
assert phishing["label"].eq(0).all()
assert legitimate["label"].eq(1).all()

columns = ["URL", "label", "source", "domain"]

external = pd.concat(
    [
        phishing[columns],
        legitimate[columns],
    ],
    ignore_index=True,
)

print("\n=== VALIDATION STRUCTURELLE ===")

assert len(external) == 3804
assert not external.isna().any().any()
assert external["URL"].is_unique
assert set(external["label"]) == {0, 1}
assert external["URL"].str.len().le(2048).all()

print("Nombre total :", len(external))
print("Valeurs manquantes :", external.isna().sum().sum())
print("Doublons :", external["URL"].duplicated().sum())
print("Labels :")
print(external["label"].value_counts())

print("\n=== CONFIDENTIALITE ===")

sensitive = external["URL"].map(detect_sensitive_patterns).map(bool)

print("URL sensibles detectees :", int(sensitive.sum()))

assert not sensitive.any()

print("\n=== CHEVAUCHEMENTS EXACTS ===")

for split in ["train", "validation", "test"]:
    known = set(
        reference.loc[
            reference["split"].eq(split),
            "URL",
        ]
    )

    overlap = int(external["URL"].isin(known).sum())
    print(split, ":", overlap)
    assert overlap == 0

extractor = tldextract.TLDExtract(
    suffix_list_urls=(),
    cache_dir=None,
    fallback_to_snapshot=True,
    include_psl_private_domains=True,
)


def get_domain(url):
    try:
        if url.startswith("//"):
            url = "http:" + url
        elif "://" not in url:
            url = "http://" + url

        host = (urlsplit(url).hostname or "").lower().rstrip(".")

        if not host or any(c.isspace() for c in host):
            return ""

        ext = extractor(host)

        return ext.top_domain_under_public_suffix or host

    except (ValueError, UnicodeError):
        return ""


print("\n=== AUDIT DES DOMAINES ===")

external["domain"] = external["URL"].map(get_domain)
reference["audit_domain"] = reference["URL"].map(get_domain)

assert external["domain"].ne("").all()

for split in ["train", "validation", "test"]:
    domains = set(
        reference.loc[
            reference["split"].eq(split),
            "audit_domain",
        ]
    )

    domains.discard("")

    external[f"domain_in_{split}"] = external["domain"].isin(domains)

print(
    external.groupby("label")[
        [
            "domain_in_train",
            "domain_in_validation",
            "domain_in_test",
        ]
    ].sum()
)

external["domain_in_reference"] = external[
    [
        "domain_in_train",
        "domain_in_validation",
        "domain_in_test",
    ]
].any(axis=1)

print("\n=== DOMAINES CONNUS ET INCONNUS ===")

print(
    pd.crosstab(
        external["label"],
        external["domain_in_train"],
    )
)

phish_domains = set(external.loc[external["label"].eq(0), "domain"])

legit_domains = set(external.loc[external["label"].eq(1), "domain"])

shared = phish_domains & legit_domains

print("Domaines phishing :", len(phish_domains))
print("Domaines legitimes :", len(legit_domains))
print("Domaines communs aux deux classes :", len(shared))

print("\n=== CARACTERISTIQUES ===")

external["url_length"] = external["URL"].str.len()

external["https_audit"] = external["URL"].str.lower().str.startswith("https://")

external["has_path"] = external["URL"].map(lambda url: urlsplit(url).path not in {"", "/"})

external["has_query"] = external["URL"].map(lambda url: bool(urlsplit(url).query))

print(external.groupby("label")["url_length"].describe())

print("\nPourcentages par classe :")

print(external.groupby("label")[["https_audit", "has_path", "has_query"]].mean().mul(100).round(2))

external = external.sample(
    frac=1,
    random_state=SEED,
).reset_index(drop=True)

external.insert(
    0,
    "sample_id",
    [f"EXT-{i:05d}" for i in range(1, len(external) + 1)],
)

output = ROOT / "external_evaluation.csv.gz"

external.to_csv(
    output,
    index=False,
    compression={"method": "gzip", "mtime": 0},
)

metadata = {
    "collection_date": "2026-12-12",
    "phishing_source": "PhishTank",
    "phishing_period": "2026-12-01 to 2026-12-12",
    "legitimate_source": "CommonCrawl",
    "legitimate_index": "CC-MAIN-2026-47",
    "legitimate_label_quality": "presumed legitimate",
    "total": len(external),
    "phishing_count": int(external["label"].eq(0).sum()),
    "legitimate_count": int(external["label"].eq(1).sum()),
    "phishing_domains": len(phish_domains),
    "legitimate_domains": len(legit_domains),
    "shared_domains": len(shared),
    "exact_overlap": 0,
    "sensitive_detections": int(sensitive.sum()),
    "known_train_domains_urls": int(external["domain_in_train"].sum()),
    "unknown_train_domains_urls": int((~external["domain_in_train"]).sum()),
    "seed": SEED,
    "phishing_sha256": sha256(PHISHING),
    "legitimate_sha256": sha256(LEGITIMATE),
    "reference_sha256": sha256(REFERENCE),
    "external_sha256": sha256(output),
}

(ROOT / "external_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8",
)

print("\n=== METADATA FINALES ===")
print(json.dumps(metadata, indent=2))

print("\nDataset externe sauvegarde.")
print("Aucune URL cible visitee.")
print("Aucun entrainement ni prediction effectue.")
