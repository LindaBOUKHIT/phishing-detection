"""Données simulées pour tester le monitoring sans l'API ni le dataset (TICKET-66).

- `--predictions N` : ajoute N fausses prédictions dans la table `predictions` ;
  avec `--drift`, les URLs sont très différentes (longues, sans HTTPS) pour provoquer la dérive.
- `--from-dataset N` : envoie à l'API N URLs tirées du dataset de référence du monitoring
  (PhiUSIIL, `config["data"]`) : un trafic « normal » qui ressemble à la référence, donc sans
  dérive. Les URLs de `--predictions` sans `--drift` sont trop uniformes pour ça (dérive > 90 %).
- `--reference` : écrit une référence simulée dans le cache (monitoring.reference_path),
  à utiliser seulement quand le dataset sur S3 n'est pas disponible.

Exemple : `uv run python -m phishing_detection.monitoring.simulate --reference --predictions 300`
"""

from __future__ import annotations

import argparse
import os
import random
from collections.abc import Iterable

import httpx
from sqlalchemy import Engine

from phishing_detection.config import load_config
from phishing_detection.features import compute_features
from phishing_detection.monitoring.db import get_engine, metadata, predictions_table
from phishing_detection.monitoring.drift import REPO_ROOT, build_features_frame

DOMAINS = [
    "google.com",
    "wikipedia.org",
    "github.com",
    "amazon.fr",
    "lemonde.fr",
    "service-public.fr",
]
PATHS = ["", "/", "/accueil", "/search?q=meteo", "/wiki/Python", "/compte"]


def normal_url(rng: random.Random) -> str:
    """URL courte et en HTTPS, proche des sites légitimes du dataset."""
    return f"https://www.{rng.choice(DOMAINS)}{rng.choice(PATHS)}"


def drifted_url(rng: random.Random) -> str:
    """URL longue, sans HTTPS, avec beaucoup de points : distribution très différente."""
    host = ".".join(
        rng.choice(["secure", "login", "verify", "account", "update"]) for _ in range(5)
    )
    token = "".join(rng.choice("abcdef0123456789") for _ in range(rng.randint(40, 120)))
    return f"http://{host}.example.xyz/session/{token}"


def insert_predictions(engine: Engine, count: int, drift: bool, seed: int = 0) -> int:
    """Ajoute `count` fausses prédictions au format du contrat C6."""
    metadata.create_all(engine, tables=[predictions_table], checkfirst=True)
    rng = random.Random(seed)
    rows = []
    for _ in range(count):
        url = drifted_url(rng) if drift else normal_url(rng)
        proba = rng.uniform(0.6, 0.99) if drift else rng.uniform(0.01, 0.4)
        rows.append(
            {
                "url": url,
                "features": compute_features(url),
                "label": "phishing" if proba >= 0.5 else "legitimate",
                "proba_phishing": proba,
                "model_version": "simulation",
            }
        )
    with engine.begin() as connection:
        connection.execute(predictions_table.insert(), rows)
    return count


def dataset_urls(count: int, seed: int = 0) -> list[str]:
    """Tire `count` URLs du dataset de référence du monitoring (même source, autre tirage)."""
    from phishing_detection.data import load_dataset

    urls = load_dataset()["URL"]
    return urls.sample(n=min(count, len(urls)), random_state=seed).tolist()


def default_api_url() -> str:
    """API_URL, sinon localhost sur API_PORT : lit le .env, comme la connexion à la base."""
    from phishing_detection.data import _load_dotenv_values

    _load_dotenv_values()
    return os.getenv("API_URL") or f"http://localhost:{os.getenv('API_PORT', '8000')}"


def send_to_api(urls: Iterable[str], api_url: str, client: httpx.Client | None = None) -> int:
    """Envoie chaque URL à POST /predict, comme le front ; renvoie le nombre de succès."""
    own_client = client is None
    client = client or httpx.Client(timeout=10.0)
    sent = 0
    try:
        for url in urls:
            response = client.post(f"{api_url.rstrip('/')}/predict", json={"url": url})
            response.raise_for_status()
            sent += 1
    finally:
        if own_client:
            client.close()
    return sent


def write_simulated_reference(size: int = 2000, seed: int = 42) -> None:
    """Écrit une référence simulée (URLs « normales ») dans le cache du monitoring."""
    rng = random.Random(seed)
    path = REPO_ROOT / load_config()["monitoring"]["reference_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    build_features_frame(normal_url(rng) for _ in range(size)).to_parquet(path, index=False)
    print(f"Référence simulée écrite : {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Données simulées pour le monitoring.")
    parser.add_argument("--predictions", type=int, default=0, help="nombre de prédictions")
    parser.add_argument("--drift", action="store_true", help="URLs très différentes")
    parser.add_argument("--reference", action="store_true", help="écrire une référence simulée")
    parser.add_argument(
        "--from-dataset",
        type=int,
        default=0,
        metavar="N",
        help="envoyer à l'API N URLs du dataset de référence (trafic normal, sans dérive)",
    )
    parser.add_argument(
        "--api-url",
        default=None,
        help="adresse de l'API pour --from-dataset (défaut : API_URL ou API_PORT du .env)",
    )
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    if args.reference:
        write_simulated_reference()
    if args.predictions:
        inserted = insert_predictions(get_engine(), args.predictions, args.drift, args.seed)
        print(f"{inserted} prédictions {'en dérive' if args.drift else 'normales'} ajoutées")
    if args.from_dataset:
        api_url = args.api_url or default_api_url()
        sent = send_to_api(dataset_urls(args.from_dataset, args.seed), api_url)
        print(f"{sent} URLs du dataset de référence envoyées à {api_url}")


if __name__ == "__main__":
    main()
