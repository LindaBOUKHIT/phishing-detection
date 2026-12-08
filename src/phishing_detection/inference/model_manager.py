import logging
from threading import Lock

from phishing_detection.inference.model import (
    get_champion_version,
    load_model_version,
)

logger = logging.getLogger(__name__)


class ModelManager:
    """Gère le modèle champion actif et son rechargement."""

    def __init__(self):
        self._active_model = (None, None)
        self._lock = Lock()
        self._reload_lock = Lock()

    def get_model(self):
        """Retourne un couple modèle/version cohérent."""

        with self._lock:
            return self._active_model

    def set_model(self, model, version: str):
        """Remplace atomiquement le modèle et sa version."""

        with self._lock:
            self._active_model = (model, version)

    def refresh(self) -> bool:
        """Recharge le champion uniquement si sa version change."""

        with self._reload_lock:
            _, current_version = self.get_model()

            try:
                champion_version = get_champion_version()

                if champion_version == current_version:
                    return False

                logger.info(
                    "Changement du champion détecté : %s -> %s",
                    current_version,
                    champion_version,
                )

                new_model = load_model_version(champion_version)

                self.set_model(new_model, champion_version)

                logger.info(
                    "Nouveau champion chargé : version %s",
                    champion_version,
                )

                return True

            except Exception:
                logger.exception(
                    "Échec du rechargement du champion. "
                    "Version conservée : %s",
                    current_version,
                )

                return False