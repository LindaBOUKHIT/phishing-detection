"""Calcul de la dérive des données avec Evidently (TICKET-66).

Compare les features des URLs de référence (données d'entraînement) aux features des
dernières prédictions enregistrées dans la table `predictions` (production), puis :
- génère le rapport HTML d'Evidently ;
- écrit un score par feature, et un score global ('dataset'), dans la table `drift`.

Lancement : `uv run python -m phishing_detection.monitoring.drift`
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from evidently import DataDefinition, Dataset, Report  # compat pandas 3 : voir __init__.py
from evidently.presets import DataDriftPreset
from sqlalchemy import Engine, select

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES, compute_features
from phishing_detection.monitoring.db import drift_table, get_engine, metadata, predictions_table

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DATASET_ROW = "dataset"  # nom de la ligne « score global » dans la table drift


@dataclass(frozen=True)
class FeatureDrift:
    """Résultat d'Evidently pour une feature."""

    feature: str
    score: float  # valeur brute d'Evidently (p-value ou distance selon la méthode)
    method: str
    threshold: float
    is_drifted: bool


@dataclass(frozen=True)
class DriftResult:
    """Dérive de chaque feature + part des features en dérive."""

    features: list[FeatureDrift]
    drift_share: float
    is_drifted: bool
    reference_rows: int
    current_rows: int


# ---------------------------------------------------------------------------
# Données
# ---------------------------------------------------------------------------


def build_features_frame(urls: Iterable[str]) -> pd.DataFrame:
    """Calcule les features C2 de chaque URL, colonnes dans l'ordre de FEATURE_NAMES."""
    rows = [compute_features(url) for url in urls]
    return pd.DataFrame(rows, columns=FEATURE_NAMES).astype(float)


def load_reference(monitoring: dict[str, Any], data: dict[str, Any]) -> pd.DataFrame:
    """Features de référence : fichier en cache, sinon calculées depuis le dataset sur S3."""
    cache = REPO_ROOT / monitoring["reference_path"]
    if cache.exists():
        reference = pd.read_parquet(cache)
        missing = [name for name in FEATURE_NAMES if name not in reference.columns]
        if not missing:
            return reference[FEATURE_NAMES]
        logger.info("Référence en cache obsolète (manque %s) : recalcul", missing)

    from phishing_detection.data.loader import load_dataset  # import tardif : accès S3

    urls = load_dataset()["URL"]
    sample_size = min(int(monitoring["reference_sample_size"]), len(urls))
    urls = urls.sample(n=sample_size, random_state=data["random_state"])
    reference = build_features_frame(urls)
    cache.parent.mkdir(parents=True, exist_ok=True)
    reference.to_parquet(cache, index=False)
    logger.info("Référence calculée sur %d URLs et mise en cache : %s", sample_size, cache)
    return reference


def load_current(engine: Engine, window: int) -> pd.DataFrame:
    """Features des `window` dernières prédictions de la table `predictions`."""
    query = (
        select(predictions_table.c.features).order_by(predictions_table.c.id.desc()).limit(window)
    )
    with engine.connect() as connection:
        rows = connection.execute(query).scalars().all()
    # JSONB arrive en dict avec PostgreSQL, en texte avec d'autres bases.
    records = [json.loads(row) if isinstance(row, str) else row for row in rows]
    # Les prédictions faites avec une ancienne version de features.py n'ont pas toutes les
    # colonnes actuelles : les garder créerait des NaN et une fausse dérive.
    complete = [record for record in records if all(name in record for name in FEATURE_NAMES)]
    if len(complete) < len(records):
        logger.info(
            "%d prédiction(s) ignorée(s) : features d'une ancienne version",
            len(records) - len(complete),
        )
    return pd.DataFrame(complete, columns=FEATURE_NAMES).astype(float)


# ---------------------------------------------------------------------------
# Calcul de la dérive
# ---------------------------------------------------------------------------


def is_value_drifted(method: str, value: float, threshold: float) -> bool:
    """Règle d'Evidently : p-value sous le seuil, ou distance au-dessus du seuil."""
    if "p_value" in method:
        return value < threshold
    return value >= threshold


def _data_definition(reference: pd.DataFrame) -> DataDefinition:
    """Features à 2 valeurs au plus (ex. tld_is_com) = catégorielles, les autres numériques."""
    categorical = [name for name in FEATURE_NAMES if reference[name].nunique() <= 2]
    numerical = [name for name in FEATURE_NAMES if name not in categorical]
    return DataDefinition(numerical_columns=numerical, categorical_columns=categorical)


def compute_drift(
    reference: pd.DataFrame, current: pd.DataFrame, drift_threshold: float
) -> tuple[DriftResult, Any]:
    """Lance Evidently et renvoie le résultat + le snapshot (pour le rapport HTML)."""
    definition = _data_definition(reference)
    snapshot = Report([DataDriftPreset()]).run(
        Dataset.from_pandas(current[FEATURE_NAMES], data_definition=definition),
        Dataset.from_pandas(reference[FEATURE_NAMES], data_definition=definition),
    )

    features: list[FeatureDrift] = []
    for metric in snapshot.dict()["metrics"]:
        config = metric.get("config", {})
        if not config.get("type", "").endswith("ValueDrift"):
            continue
        value = float(metric["value"])
        threshold = float(config["threshold"])
        features.append(
            FeatureDrift(
                feature=config["column"],
                score=value,
                method=config["method"],
                threshold=threshold,
                is_drifted=is_value_drifted(config["method"], value, threshold),
            )
        )

    drift_share = sum(f.is_drifted for f in features) / len(features) if features else 0.0
    result = DriftResult(
        features=features,
        drift_share=drift_share,
        is_drifted=drift_share >= drift_threshold,
        reference_rows=len(reference),
        current_rows=len(current),
    )
    return result, snapshot


# ---------------------------------------------------------------------------
# Sorties
# ---------------------------------------------------------------------------


def save_report(snapshot: Any, path: Path) -> Path:
    """Enregistre le rapport HTML d'Evidently."""
    path.parent.mkdir(parents=True, exist_ok=True)
    snapshot.save_html(str(path))
    return path


def write_drift(engine: Engine, result: DriftResult, computed_at: datetime | None = None) -> int:
    """Écrit une ligne par feature + une ligne 'dataset' dans la table `drift`."""
    metadata.create_all(engine, tables=[drift_table], checkfirst=True)
    timestamp = computed_at or datetime.now(UTC)
    rows = [
        {
            "feature": f.feature,
            "drift_score": f.score,
            "is_drifted": f.is_drifted,
            "computed_at": timestamp,
        }
        for f in result.features
    ]
    rows.append(
        {
            "feature": DATASET_ROW,
            "drift_score": result.drift_share,
            "is_drifted": result.is_drifted,
            "computed_at": timestamp,
        }
    )
    with engine.begin() as connection:
        connection.execute(drift_table.insert(), rows)
    return len(rows)


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------


def run(config_path: str | Path | None = None, engine: Engine | None = None) -> DriftResult | None:
    """Calcule la dérive des dernières prédictions ; None s'il n'y en a pas assez."""
    config = load_config(config_path)
    monitoring = config["monitoring"]
    engine = engine or get_engine()

    current = load_current(engine, int(monitoring["current_window"]))
    if len(current) < int(monitoring["min_current_rows"]):
        logger.warning(
            "Seulement %d prédictions (minimum %s) : dérive non calculée",
            len(current),
            monitoring["min_current_rows"],
        )
        return None

    reference = load_reference(monitoring, config["data"])
    result, snapshot = compute_drift(reference, current, float(monitoring["drift_threshold"]))
    report = save_report(snapshot, REPO_ROOT / monitoring["report_path"])
    write_drift(engine, result)

    logger.info(
        "Dérive : %.0f %% des features (%d réf. / %d prod.) -> %s. Rapport : %s",
        result.drift_share * 100,
        result.reference_rows,
        result.current_rows,
        "ALERTE" if result.is_drifted else "ok",
        report,
    )
    _maybe_retrain(config, result, engine)
    return result


def _maybe_retrain(
    config: dict[str, Any], result: DriftResult, engine: Engine | None = None
) -> None:
    """Dérive -> réentraînement automatique (TICKET-77). Un échec n'arrête pas le monitoring."""
    if not (result.is_drifted and config["monitoring"].get("auto_retrain", False)):
        return
    try:
        from phishing_detection.monitoring.retrain import maybe_retrain  # import tardif : MLflow

        outcome = maybe_retrain(config, result.is_drifted, engine=engine)
        logger.info("Réentraînement automatique : %s", outcome.reason)
    except Exception:
        logger.exception("Échec du réentraînement automatique, nouvel essai au prochain calcul")


def run_forever(
    config_path: str | Path | None = None,
    interval_seconds: float | None = None,
    max_runs: int | None = None,
) -> None:
    """Relance `run` à intervalle régulier (TICKET-76). Une erreur n'arrête pas la boucle."""
    interval = interval_seconds or float(load_config(config_path)["monitoring"]["interval_seconds"])
    runs = 0
    while max_runs is None or runs < max_runs:
        try:
            run(config_path)
        except Exception:  # base pas encore prête, référence absente… : on réessaiera
            logger.exception("Échec du calcul de dérive, nouvel essai dans %.0f s", interval)
        runs += 1
        if max_runs is None or runs < max_runs:
            time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="Calcule la dérive des données (Evidently).")
    parser.add_argument("--config", help="chemin de config.yaml (défaut : racine du repo)")
    parser.add_argument(
        "--loop",
        action="store_true",
        help="relancer le calcul toutes les monitoring.interval_seconds (config.yaml)",
    )
    parser.add_argument("--every", type=float, help="intervalle en secondes (remplace la config)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.loop or args.every:
        run_forever(args.config, args.every)
    else:
        run(args.config)


if __name__ == "__main__":
    main()
