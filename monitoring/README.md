# Monitoring (bloc 8) : Evidently + Grafana

TICKET-66 (essai) puis TICKET-76 (tableau de bord complet, alerte, exécution régulière).

```
predictions (PostgreSQL, rempli par l'API)
        │  features des N dernières prédictions
        ▼
drift.py ── Evidently compare à la référence (features des URLs d'entraînement)
        │
        ├── reports/drift_report.html   (rapport Evidently, non versionné)
        └── table drift                 (un score par feature + 'dataset')
                │
                ▼
             Grafana (tableau de bord « Phishing Detection : monitoring »)
```

## Lancer en local

1. Copier `.env.example` en `.env` (à la racine) et choisir les mots de passe.
2. Sans le dataset sur S3, écrire une référence simulée (dans `data/`) :
   ```
   uv run python -m phishing_detection.monitoring.simulate --reference
   ```
3. Démarrer PostgreSQL, Grafana et le service `drift` (services du `docker-compose.yml`
   racine ; `drift` relance le calcul toutes les `monitoring.interval_seconds`, 60 s par défaut) :
   ```
   docker compose up -d --build postgres grafana drift
   ```
   Grafana lit la même base que celle où l'API écrit les prédictions.
4. Sans l'API, simuler des prédictions :
   ```
   uv run python -m phishing_detection.monitoring.simulate --predictions 200
   ```
   → au calcul suivant : 0 % de dérive, `reports/drift_report.html` mis à jour.
5. Grafana : http://localhost:3000 (identifiants `GF_SECURITY_ADMIN_*` du `.env`),
   dossier **Phishing Detection** : tableau de bord et alerte « Dérive des données détectée ».

Si les ports 5432 ou 3000 sont déjà pris sur votre machine, changez `POSTGRES_PORT` et
`GRAFANA_PORT` dans `.env` (ex. 5433 et 3001) : le compose et `drift.py` les utilisent.

### Déclencher l'alerte (démo)

```
uv run python -m phishing_detection.monitoring.simulate --predictions 300 --drift
```
Dans les 2 minutes : le service `drift` mesure 100 % de dérive (logs :
`docker compose logs drift`), le tableau de bord passe au
rouge et l'alerte Grafana passe à **Firing**.

Calcul ponctuel, sans le service : `uv run python -m phishing_detection.monitoring.drift`.

### Alerte

Règle provisionnée dans `grafana/provisioning/alerting/drift-alert.yml`, évaluée chaque minute :
elle se déclenche quand le dernier calcul marque la ligne `dataset` « en dérive ». C'est
`drift.py` qui en décide avec `monitoring.drift_threshold` : le seuil n'existe qu'à un endroit.
Aucun canal de notification (e-mail, Slack…) n'est configuré : l'alerte est visible dans Grafana
(menu Alerting et panneau « Alerte de dérive » du tableau de bord).

## Réglages (`config.yaml`, section `monitoring`)

| Clé | Rôle |
|-----|------|
| `drift_threshold` | part de features en dérive qui déclenche l'alerte (0,3) |
| `current_window` | nombre de dernières prédictions comparées à la référence |
| `min_current_rows` | en dessous, la dérive n'est pas calculée |
| `reference_sample_size` | URLs du dataset tirées pour la référence |
| `reference_path` | cache de la référence (`data/`, non versionné) |
| `report_path` | rapport HTML d'Evidently (`reports/`, non versionné) |
| `interval_seconds` | fréquence du calcul par le service `drift` (60 s) |

## Points d'attention

- **Evidently 0.7.23 et pandas 3** : la dernière version d'Evidently n'est pas compatible avec
  pandas 3 (exigé par le projet). Un correctif de 3 lignes est appliqué dans
  `src/phishing_detection/monitoring/_evidently_compat.py` ; à retirer quand Evidently sera à jour.
- **Score de dérive** : c'est la valeur brute d'Evidently, dont la méthode dépend de la feature
  et de la taille des données (distance de Wasserstein ou de Jensen-Shannon au-delà de 1 000 lignes,
  p-value en dessous). `is_drifted` applique la bonne règle dans les deux cas.
- **Référence** : pour l'instant un échantillon de tout le dataset. Quand le pipeline (TICKET-43)
  produira un jeu d'entraînement, il faudra prendre ce jeu-là.
- La table `predictions` est créée par l'API (TICKET-47) ; `simulate.py` ne la crée que pour les tests.
