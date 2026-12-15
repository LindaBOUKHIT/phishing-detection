import hashlib
import json
import os
import random
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import requests
import tldextract

from phishing_detection.data.privacy import detect_sensitive_patterns

ROOT = Path("data/ticket79")
RAW = ROOT / "raw/cc_validated"
OUT = ROOT / "processed"

RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

INDEX = "CC-MAIN-2026-47"
ENDPOINT = f"https://index.commoncrawl.org/{INDEX}-index"

SEED = 42
MAX_PER_DOMAIN = 50
MAX_PAGES = 2
MAX_RETRIES = 2
DELAY = 5

HOSTS = [
    "www.gov.uk",
    "www.service-public.fr",
    "www.ameli.fr",
    "www.who.int",
    "www.un.org",
    "www.nasa.gov",
    "www.esa.int",
    "www.insee.fr",
    "www.microsoft.com",
    "www.apple.com",
    "www.intel.com",
    "www.ibm.com",
    "www.python.org",
    "docs.python.org",
    "developer.mozilla.org",
    "www.w3.org",
    "www.ikea.com",
    "www.decathlon.fr",
    "www.fnac.com",
    "www.mit.edu",
    "www.stanford.edu",
    "www.harvard.edu",
    "www.cam.ac.uk",
    "www.ox.ac.uk",
    "www.lcl.fr",
    "www.credit-agricole.fr",
    "www.sncf.com",
    "www.airfrance.fr",
    "www.france24.com",
    "www.cdc.gov",
    "www.nih.gov",
    "www.fda.gov",
    "www.noaa.gov",
    "www.usgs.gov",
    "www.canada.ca",
    "www.australia.gov.au",
    "www.oecd.org",
    "www.unesco.org",
    "www.unicef.org",
    "www.worldbank.org",
    "www.imf.org",
    "www.ilo.org",
    "www.fao.org",
    "www.cnrs.fr",
    "www.inria.fr",
    "www.pasteur.fr",
    "www.cern.ch",
    "www.berkeley.edu",
    "www.yale.edu",
    "www.princeton.edu",
    "www.ed.ac.uk",
    "www.ucl.ac.uk",
    "www.ethz.ch",
    "www.epfl.ch",
    "www.debian.org",
    "www.ubuntu.com",
    "www.apache.org",
    "www.gnu.org",
    "www.rust-lang.org",
    "www.postgresql.org",
    "www.sqlite.org",
    "www.r-project.org",
    "www.khanacademy.org",
    "www.britannica.com",
    "www.louvre.fr",
    "www.bnf.fr",
    "www.metmuseum.org",
    "www.si.edu",
    "www.royalmail.com",
    "www.lufthansa.com",
    "www.renault.fr",
    "www.toyota.com",
]

HOSTS = list(dict.fromkeys(HOSTS))
random.Random(SEED).shuffle(HOSTS)

extractor = tldextract.TLDExtract(
    suffix_list_urls=(),
    cache_dir=None,
    fallback_to_snapshot=True,
    include_psl_private_domains=True,
)

session = requests.Session()
session.headers["User-Agent"] = "Academic-Phishing-Detection-TICKET79/2.0"

reference = pd.read_csv(
    os.environ["PHISHING_DATASET_PATH"],
    compression="gzip",
)

phishing = pd.read_csv(OUT / "phishing_candidates.csv.gz")

TARGET = len(phishing)

excluded = set(reference["URL"]) | set(phishing["URL"])
phishing_domains = set(phishing["domain"])

records = {}
report = []
rejected = Counter()
raw_hashes = {}


class RateLimitReached(Exception):
    pass


def fetch(params):
    for attempt in range(MAX_RETRIES + 1):
        try:
            time.sleep(DELAY)

            response = session.get(
                ENDPOINT,
                params=params,
                timeout=(15, 120),
                allow_redirects=False,
            )

            if response.status_code == 429:
                raise RateLimitReached("HTTP 429")

            if response.status_code == 404:
                return None

            response.raise_for_status()

            if response.status_code != 200:
                raise ValueError(f"Unexpected HTTP {response.status_code}")

            return response.text

        except requests.RequestException:
            if attempt == MAX_RETRIES:
                raise

            time.sleep(10 * (attempt + 1))


def parse_records(body):
    items = []

    for line in body.splitlines():
        if not line.strip():
            continue

        item = json.loads(line)

        required = {"url", "timestamp", "status", "mime"}

        if not isinstance(item, dict):
            raise ValueError("Invalid record")

        if not required.issubset(item):
            raise ValueError("Incomplete record")

        items.append(item)

    return items


def collect_page(host, page):
    cache = RAW / f"{INDEX}_{host}_{page}.jsonl"

    params = {
        "url": f"{host}/*",
        "output": "json",
        "filter": [
            "status:200",
            "mime:text/html",
        ],
        "pageSize": 1,
        "page": page,
    }

    if cache.exists():
        try:
            body = cache.read_text(encoding="utf-8")
            items = parse_records(body)

            raw_hashes[cache.name] = hashlib.sha256(cache.read_bytes()).hexdigest()

            return items

        except (ValueError, UnicodeError):
            print("  Cache invalide, nouvelle requete")

    for attempt in range(MAX_RETRIES + 1):
        body = fetch(params)

        if body is None:
            return []

        try:
            items = parse_records(body)

            cache.write_text(body, encoding="utf-8")

            raw_hashes[cache.name] = hashlib.sha256(cache.read_bytes()).hexdigest()

            return items

        except ValueError:
            if attempt == MAX_RETRIES:
                raise

            print("  Reponse invalide, nouvelle tentative")
            time.sleep(15)


def get_domain(host):
    ext = extractor(host)
    return ext.top_domain_under_public_suffix or host


domain_counts = Counter()

print("Objectif :", TARGET)
print("Hosts candidats :", len(HOSTS))
print("Limite par domaine :", MAX_PER_DOMAIN)

try:
    for i, host in enumerate(HOSTS, 1):
        domain = get_domain(host)

        if domain in phishing_domains:
            continue

        if domain_counts[domain] >= MAX_PER_DOMAIN:
            continue

        print(f"\n[{i}/{len(HOSTS)}] {host}")

        before = len(records)

        try:
            page_count = fetch(
                {
                    "url": f"{host}/*",
                    "output": "json",
                    "filter": [
                        "status:200",
                        "mime:text/html",
                    ],
                    "pageSize": 1,
                    "showNumPages": "true",
                }
            )

            if page_count is None:
                pages = 0
            else:
                pages = int(json.loads(page_count)["pages"])

            print("  Pages disponibles :", pages)

            page_ids = list(range(pages))
            random.Random(f"{SEED}:{host}").shuffle(page_ids)

            for page in page_ids[:MAX_PAGES]:
                items = collect_page(host, page)

                random.Random(f"{SEED}:{host}:{page}").shuffle(items)

                for item in items:
                    url = item["url"]

                    if not isinstance(url, str):
                        rejected["invalid_type"] += 1
                        continue

                    try:
                        parts = urlsplit(url)

                        if parts.scheme not in {"http", "https"}:
                            rejected["invalid_scheme"] += 1
                            continue

                        if parts.hostname != host:
                            rejected["unexpected_host"] += 1
                            continue

                        if parts.username is not None:
                            rejected["credentials"] += 1
                            continue

                        if len(url) > 2048:
                            rejected["too_long"] += 1
                            continue

                        if any(c.isspace() for c in url):
                            rejected["whitespace"] += 1
                            continue

                        if item["status"] != "200":
                            rejected["invalid_status"] += 1
                            continue

                        if item["mime"] != "text/html":
                            rejected["invalid_mime"] += 1
                            continue

                        if not item["timestamp"].startswith("202611"):
                            rejected["invalid_date"] += 1
                            continue

                        if url in excluded:
                            rejected["overlap"] += 1
                            continue

                        if url in records:
                            rejected["duplicate"] += 1
                            continue

                        if detect_sensitive_patterns(url):
                            rejected["sensitive"] += 1
                            continue

                        if domain_counts[domain] >= MAX_PER_DOMAIN:
                            break

                        records[url] = {
                            "URL": url,
                            "label": 1,
                            "source": "CommonCrawl",
                            "domain": domain,
                            "host": host,
                            "capture_timestamp": item["timestamp"],
                            "has_path": parts.path not in {"", "/"},
                            "has_query": bool(parts.query),
                            "is_https": parts.scheme == "https",
                        }

                        domain_counts[domain] += 1

                    except (ValueError, UnicodeError):
                        rejected["invalid_url"] += 1

                if domain_counts[domain] >= MAX_PER_DOMAIN:
                    break

            report.append(
                {
                    "host": host,
                    "pages": pages,
                    "accepted": len(records) - before,
                    "status": "ok",
                }
            )

        except (requests.RequestException, ValueError, KeyError) as error:
            report.append(
                {
                    "host": host,
                    "accepted": len(records) - before,
                    "status": type(error).__name__,
                    "http_status": getattr(
                        getattr(error, "response", None),
                        "status_code",
                        None,
                    ),
                }
            )

            print("  Erreur :", type(error).__name__)

        print("  URLs collectees :", len(records))
        print("  Domaines :", len(domain_counts))

        if len(records) >= TARGET and len(domain_counts) >= 40:
            break

except RateLimitReached:
    print("Limite API atteinte. Arret propre de la collecte.")

finally:
    session.close()

if not records:
    raise RuntimeError("Aucune URL collectee")

df = pd.DataFrame(records.values())

if len(df) > TARGET:
    df = df.sample(n=TARGET, random_state=SEED)

df = df.sort_values("URL").reset_index(drop=True)

assert df["URL"].is_unique
assert not df["URL"].isin(excluded).any()
assert not df["URL"].map(detect_sensitive_patterns).map(bool).any()
assert df["domain"].value_counts().max() <= MAX_PER_DOMAIN

output = OUT / "legitimate_candidates_v2.csv.gz"

df.to_csv(
    output,
    index=False,
    compression={"method": "gzip", "mtime": 0},
)

metadata = {
    "source": "CommonCrawl",
    "index": INDEX,
    "target_count": TARGET,
    "final_count": len(df),
    "seed": SEED,
    "unique_domains": int(df["domain"].nunique()),
    "max_per_domain": MAX_PER_DOMAIN,
    "https_pct": float(df["is_https"].mean() * 100),
    "path_pct": float(df["has_path"].mean() * 100),
    "query_pct": float(df["has_query"].mean() * 100),
    "rejected": dict(rejected),
    "collection_report": report,
    "raw_hashes": raw_hashes,
    "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
}

(OUT / "legitimate_metadata_v2.json").write_text(
    json.dumps(metadata, indent=2),
    encoding="utf-8",
)

print("\n=== RESULTATS FINAUX ===")

for key, value in metadata.items():
    if key not in {"collection_report", "raw_hashes"}:
        print(key, ":", value)

print("\n=== REPARTITION PAR DOMAINE ===")
print(df["domain"].value_counts())

print("\n=== LONGUEUR DES URL ===")
print(df["URL"].str.len().describe())

print("\nObjectif atteint :", len(df) == TARGET)
print("Aucune URL cible visitee.")
