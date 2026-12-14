"""Réentraînement automatique quand la dérive est détectée (TICKET-77).

La boucle du schéma : dérive → réentraînement → comparaison avec le champion →
nouveau `@champion` si le modèle est meilleur → l'API le recharge seule (TICKET-63).

- Déclenché par le service `drift` (`drift.run`) quand la part de features en dérive
  dépasse `monitoring.drift_threshold`.
- Réutilise `register()` : mêmes seuils, même comparaison avec le champion (F1 strictement
  supérieur), même dataset que le premier lancement (`bootstrap.TRAINING_DATASET_VERSION`).
- Une pause (`monitoring.retrain_cooldown_hours`) évite de réentraîner à chaque calcul
  tant que la dérive dure. Le dernier réentraînement est retrouvé dans MLflow grâce au
  tag `trigger` du run, donc pas de table en plus.
- `monitoring.auto_retrain: false` coupe le déclenchement automatique.

Lancement manuel : `uv run python -m phishing_detection.monitoring.retrain`
"""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import mlflow
from mlflow.tracking import MlflowClient
from sqlalchemy import Engine

from phishing_detection.bootstrap import TRAINING_DATASET_VERSION
from phishing_detection.config import load_config
from phishing_detection.training.lock import TrainingInProgressError, training_lock
from phishing_detection.training.register import register

logger = logging.getLogger(__name__)

TRIGGER_TAG = "trigger"
DRIFT_TRIGGER = "drift"
MANUAL_TRIGGER = "manual"

Trainer = Callable[..., tuple[str, bool]]


@dataclass(frozen=True)
class RetrainOutcome:
    """Ce qui s'est passé, pour les logs et les tests."""

    retrained: bool
    reason: str
    version: str | None = None
    promoted: bool = False


def _client(config: dict[str, Any]) -> MlflowClient:
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not tracking_uri:
        raise ValueError("Définir MLFLOW_TRACKING_URI pour réentraîner le modèle.")
    mlflow.set_tracking_uri(tracking_uri)
    return MlflowClient()


def last_retrain_at(client: MlflowClient, config: dict[str, Any]) -> datetime | None:
    """Date du dernier réentraînement déclenché par la dérive (None s'il n'y en a pas)."""
    experiment = client.get_experiment_by_name(config["mlflow"]["experiment"])
    if experiment is None:
        return None
    runs = client.search_runs(
        [experiment.experiment_id],
        filter_string=f"tags.{TRIGGER_TAG} = '{DRIFT_TRIGGER}'",
        order_by=["attributes.start_time DESC"],
        max_results=1,
    )
    if not runs:
        return None
    return datetime.fromtimestamp(runs[0].info.start_time / 1000, tz=UTC)


def tag_trigger(client: MlflowClient, config: dict[str, Any], version: str, trigger: str) -> None:
    """Marque le run de cette version : on saura qu'il vient d'un réentraînement."""
    model_version = client.get_model_version(config["mlflow"]["registered_model"], version)
    client.set_tag(model_version.run_id, TRIGGER_TAG, trigger)


def retrain(
    config: dict[str, Any],
    trigger: str = MANUAL_TRIGGER,
    client: MlflowClient | None = None,
    trainer: Trainer = register,
    engine: Engine | None = None,
) -> RetrainOutcome:
    """Relance le pipeline complet ; register() décide seul de la promotion.

    Le verrou commun avec POST /train (`training_lock`) empêche deux entraînements en même
    temps : sinon deux promotions concurrentes pourraient se croiser dans MLflow.
    """
    client = client or _client(config)
    logger.info("Réentraînement (%s) sur le dataset %s…", trigger, TRAINING_DATASET_VERSION)
    with training_lock(engine):
        version, promoted = trainer(config, dataset_version=TRAINING_DATASET_VERSION)
    tag_trigger(client, config, version, trigger)
    alias = config["mlflow"]["champion_alias" if promoted else "challenger_alias"]
    logger.info("Réentraînement terminé : version %s -> @%s", version, alias)
    return RetrainOutcome(True, f"version {version} -> @{alias}", version, promoted)


def maybe_retrain(
    config: dict[str, Any],
    is_drifted: bool,
    now: datetime | None = None,
    client: MlflowClient | None = None,
    trainer: Trainer = register,
    engine: Engine | None = None,
) -> RetrainOutcome:
    """Réentraîne si la dérive est là, si c'est activé, et si la pause est passée."""
    monitoring = config["monitoring"]
    if not is_drifted:
        return RetrainOutcome(False, "pas de dérive")
    if not monitoring.get("auto_retrain", False):
        return RetrainOutcome(False, "réentraînement automatique désactivé")

    client = client or _client(config)
    now = now or datetime.now(UTC)
    cooldown = timedelta(hours=float(monitoring.get("retrain_cooldown_hours", 24)))
    last = last_retrain_at(client, config)
    if last is not None and now - last < cooldown:
        next_at = (last + cooldown).isoformat(timespec="minutes")
        logger.info(
            "Dérive détectée, mais dernier réentraînement trop récent (prochain : %s)", next_at
        )
        return RetrainOutcome(False, f"pause jusqu'à {next_at}")

    try:
        return retrain(config, trigger=DRIFT_TRIGGER, client=client, trainer=trainer, engine=engine)
    except TrainingInProgressError:
        logger.info("Dérive détectée, mais un entraînement est déjà en cours (POST /train)")
        return RetrainOutcome(False, "entraînement déjà en cours")


def main() -> None:
    """Réentraînement manuel, sans attendre la dérive (ni la pause)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=None, help="chemin de config.yaml")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")
    outcome = retrain(load_config(args.config))
    print(outcome.reason)


if __name__ == "__main__":
    main()
