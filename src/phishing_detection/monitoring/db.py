"""Tables et connexion utilisées par le monitoring.

Elles sont définies une seule fois dans `phishing_detection.db` (contrat C6), partagé avec
l'API : ce module les réexporte pour garder les imports du monitoring inchangés.
"""

from phishing_detection.db import (
    database_url,
    drift_table,
    feedback_table,
    get_engine,
    metadata,
    predictions_table,
)

__all__ = [
    "database_url",
    "drift_table",
    "feedback_table",
    "get_engine",
    "metadata",
    "predictions_table",
]
