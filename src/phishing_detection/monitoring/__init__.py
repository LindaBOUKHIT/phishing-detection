"""Monitoring : dérive des données (Evidently), lue par Grafana.

Le correctif de compatibilité pandas 3 est appliqué ici, avant tout import d'Evidently
par les modules du paquet.
"""

from phishing_detection.monitoring import _evidently_compat  # noqa: F401
