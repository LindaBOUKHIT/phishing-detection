import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import tldextract

from phishing_detection.data.privacy import detect_sensitive_patterns

ROOT = Path("data/ticket79")
RAW = ROOT / "raw/online-valid.csv.bz2"
OUTPUT = ROOT / "processed"
OUTPUT.mkdir(parents=True, exist_ok=True)

extractor = tldextract.TLDExtract(
    suffix_list_urls=(),
    cache_dir=None,
    fallback_to_snapshot=True,
    include_psl_private_domains=True,
)


def get_host(url):
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() not in {"http", "https"}:
            return ""
        host = (parts.hostname or "").lower().rstrip(".")
        if not host or any(c.isspace() for c in host):
            return ""
        return host
    except (ValueError, UnicodeError):
        return ""


def get_domain(url):
    host = get_host(url)
    if not host:
        return ""
    result = extractor(host)
    return result.top_domain_under_public_suffix or host


print("=== CHARGEMENT ===")

dataset = pd.read_csv(
    os.environ["PHISHING_DATASET_PATH"],
    compression="gzip",
)

df = pd.read_csv(RAW, compression="bz2")

df["submission_time"] = pd.to_datetime(df["submission_time"], utc=True, errors="coerce")

df["verification_time"] = pd.to_datetime(df["verification_time"], utc=True, errors="coerce")

start = pd.Timestamp("2026-12-01", tz="UTC")
end = pd.Timestamp("2026-12-12 14:42:59", tz="UTC")

df = (
    df.loc[
        df["submission_time"].between(start, end)
        & df["verification_time"].notna()
        & df["verification_time"].le(end)
        & df["verified"].eq("yes")
        & df["online"].eq("yes")
    ]
    .drop_duplicates("url")
    .copy()
)

initial = len(df)
print("Phishing recents :", initial)

print("\n=== VALIDITE DES URL ===")

valid = df["url"].map(get_host).ne("")
print("URL invalides :", int((~valid).sum()))
df = df.loc[valid].copy()

length_ok = df["url"].str.len().le(2048)
print("URL de plus de 2048 caracteres :", int((~length_ok).sum()))
df = df.loc[length_ok].copy()

print("\n=== CONFIDENTIALITE ===")

detections = df["url"].map(detect_sensitive_patterns)

categories = Counter(category for result in detections for category in result)

sensitive = detections.map(bool)

print("URL sensibles :", int(sensitive.sum()))
print("Categories :", dict(categories))

df = df.loc[~sensitive].copy()

print("\n=== CHEVAUCHEMENTS EXACTS ===")

for split in ["train", "validation", "test"]:
    known = set(dataset.loc[dataset["split"].eq(split), "URL"])
    count = int(df["url"].isin(known).sum())
    print(split, ":", count)

overlap = df["url"].isin(set(dataset["URL"]))

print("Total chevauchements :", int(overlap.sum()))

df = df.loc[~overlap].copy()

print("\n=== CHEVAUCHEMENTS DES DOMAINES ===")

df["domain"] = df["url"].map(get_domain)


# Meme extraction pour les deux datasets.
# Les URL sans schema sont traitees comme des URL HTTP
# uniquement pour identifier leur domaine.
def reference_domain(url):
    if url.startswith("//"):
        url = "http:" + url
    elif "://" not in url:
        url = "http://" + url
    return get_domain(url)


dataset["audit_domain"] = dataset["URL"].map(reference_domain)

for split in ["train", "validation", "test"]:
    domains = set(
        dataset.loc[
            dataset["split"].eq(split),
            "audit_domain",
        ]
    )
    domains.discard("")

    df[f"domain_in_{split}"] = df["domain"].isin(domains)

    print(
        split,
        "domaines connus :",
        int(df[f"domain_in_{split}"].sum()),
    )

print("\n=== DIVERSITE ===")

print("Domaines uniques :", df["domain"].nunique())

print(
    "HTTPS :",
    round(df["url"].str.lower().str.startswith("https://").mean() * 100, 2),
    "%",
)

print("Longueur des URL :")
print(df["url"].str.len().describe())

print("\n=== RESULTAT FINAL ===")

df = df.rename(columns={"url": "URL"})
df["label"] = 0
df["source"] = "PhishTank"

columns = [
    "URL",
    "label",
    "source",
    "phish_id",
    "submission_time",
    "verification_time",
    "domain",
    "domain_in_train",
    "domain_in_validation",
    "domain_in_test",
]

df = df[columns].sort_values("phish_id")

output = OUTPUT / "phishing_candidates.csv.gz"

df.to_csv(
    output,
    index=False,
    compression={"method": "gzip", "mtime": 0},
)

metadata = {
    "source": "PhishTank",
    "collection_date": "2026-12-12",
    "initial_recent_count": initial,
    "final_count": len(df),
    "unique_domains": int(df["domain"].nunique()),
    "known_train_domains_urls": int(df["domain_in_train"].sum()),
    "unknown_train_domains_urls": int((~df["domain_in_train"]).sum()),
    "raw_sha256": hashlib.sha256(RAW.read_bytes()).hexdigest(),
    "processed_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
}

(OUTPUT / "phishing_metadata.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8",
)

print(json.dumps(metadata, indent=2))
print("\nAudit termine. Aucune URL visitee.")
