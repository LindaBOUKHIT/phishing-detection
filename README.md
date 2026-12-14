# 🛡️ Phishing Detection : plateforme MLOps de détection d'URLs malveillantes

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-0194E2?logo=mlflow&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

> Projet académique MLOps, livré le **15 décembre 2026**.
> Le modèle est une aide à la décision : un verdict « légitime » ne garantit pas qu'un lien est sûr.

La plateforme estime si une URL est **légitime** ✅ ou **de phishing** 🎣 à partir de **la seule
adresse**, sans ouvrir la page. Elle couvre tout le cycle de vie du modèle :

- 📦 données versionnées sur S3, avec empreinte SHA-256 ;
- 🔁 pipeline scikit-learn reproductible : cleaning, training, validation ;
- 🏆 suivi MLflow et promotion automatique du meilleur modèle (`@champion`) ;
- ⚡ API FastAPI, interface React, prédictions enregistrées dans PostgreSQL ;
- 📊 monitoring de la dérive (Evidently, Grafana) et réentraînement automatique ;
- 🐳 tout se lance avec `docker compose up`.

---

## Architecture

![Architecture du projet](docs/images/architecture.png)

| Service | Rôle |
|---|---|
| **init + RustFS (S3)** | Télécharge et vérifie les datasets, entraîne le premier champion |
| **MLflow** | Runs, métriques, artefacts et registre des modèles (`@champion`, `@challenger`) |
| **api (FastAPI)** | Prédiction, entraînement, historique, signalements |
| **front (React)** | Formulaire, verdict expliqué, historique |
| **PostgreSQL** | Prédictions, signalements, scores de dérive, métadonnées MLflow |
| **drift + Grafana** | Calcul de la dérive, tableau de bord, alerte et réentraînement |

---

## Données

- **PhiUSIIL** ([UCI #967](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset)),
  enrichi avec OWS, ISCX-URL2016 et LegitPhish : **373 817 URLs** (dataset v1.1.0,
  [release GitHub](https://github.com/LindaBOUKHIT/phishing-detection/releases/tag/dataset-v1.1.0)).
- Découpage **par domaine** : train 223 563, validation 77 117, test réservé 73 137. Un même
  domaine n'apparaît jamais dans deux partitions.
- Les colonnes calculées sur le **HTML** de la page sont exclues : elles n'existent pas quand l'API
  reçoit une simple URL.
- Les données ne sont pas dans git : elles sont téléchargées par `init` et stockées sur S3.

Détails : [construction du dataset](docs/dataset_v1.md), [sources et droits](docs/dataset_licenses.md).

---

## Exploration et choix du modèle

| Notebook | Contenu |
|---|---|
| `01_eda` | Qualité des données, doublons, fuites, colonnes HTML écartées |
| `03_eda_bias_correction` | Biais de PhiUSIIL (aucune URL légitime avec chemin) et dataset enrichi |
| `02_modeles` | 4 familles de modèles, 8 essais suivis dans MLflow |
| `04_pipelines_transformations` | 2 pipelines × 2 transformations × 2 modèles, suivis dans MLflow |
| `03_urls_reelles` | Évaluation sur 3 804 URLs réelles récentes |

**Modèle retenu : HistGradientBoostingClassifier** (meilleur F1, environ 2 ms par URL), sur
12 features calculées à partir du texte de l'URL par `features.py`, le même module à
l'entraînement et dans l'API (test de parité).

---

## Pipeline d'entraînement

1. **Cleaning** : validation du schéma et nettoyage, sur le train seulement.
2. **Training** : `StandardScaler` et classifieur dans un même pipeline scikit-learn, ajusté sur le train.
3. **Validation** : seuils de `config.yaml` (accuracy ≥ 0,80 et F1 phishing ≥ 0,75). Le modèle
   devient `@champion` s'il les atteint **et** bat le champion actuel ; sinon il reçoit
   `@challenger` et le modèle servi ne change pas.

Chaque run MLflow garde les paramètres, les métriques, l'empreinte des données, la configuration,
le commit et la version des features.

---

## Résultats

| | Accuracy | F1 phishing | Précision | Rappel |
|---|---:|---:|---:|---:|
| Validation (77 117 URLs) | 87,0 % | 82,5 % | 88,6 % | 77,1 % |
| **Test réservé** (73 137 URLs) | **87,6 %** | **84,5 %** | 92,5 % | 77,8 % |
| URLs réelles récentes (3 804) | 61,2 % | 70,0 % | 57,1 % | 90,3 % |

Les seuils sont dépassés en interne. Sur des URLs réelles récentes, le modèle détecte 90 % du
phishing mais produit **68 % de faux positifs** sur les sites légitimes : c'est sa principale
limite. Voir la [carte du modèle](docs/model_card.md).

---

## API

| Endpoint | Rôle |
|---|---|
| `GET /health` | Disponibilité du modèle et versions |
| `POST /predict` | Verdict, probabilité, 3 explications, version du modèle, id en base |
| `POST /train` | Cleaning, training, validation ; renvoie statut, `run_id`, métriques, seuils et décision |
| `GET /history` | Dernières prédictions |
| `POST /feedback` | Bouton « Le modèle s'est trompé » |

Les URLs sont masquées (e-mails, jetons) avant d'être enregistrées. Si `TRAIN_API_KEY` est défini
dans le `.env`, `POST /train` exige l'en-tête `X-API-Key`.

---

## Monitoring

Le service `drift` compare chaque minute les dernières prédictions à une référence (Evidently).
Grafana affiche le volume, la part de phishing et la dérive, avec une alerte à 30 %. En cas de
dérive, un réentraînement est lancé (au plus une fois par heure) et suit les mêmes règles de
promotion. Voir le [guide du monitoring](monitoring/README.md).

---

## Installation et lancement

Prérequis : **Docker Desktop** et **Git** (**uv** seulement pour développer).

```bash
git clone https://github.com/LindaBOUKHIT/phishing-detection.git
cd phishing-detection
cp .env.example .env          # PowerShell : Copy-Item .env.example .env
docker compose up -d --build
```

Au premier lancement, `init` télécharge les données et entraîne le premier champion (quelques
minutes). Suivre avec `docker compose logs -f init`, puis attendre que `GET /health` réponde.

| Service | Adresse |
|---|---|
| Application | http://localhost:8080 |
| API (documentation) | http://localhost:8000/docs |
| MLflow | http://localhost:5000 |
| Grafana | http://localhost:3000 (identifiants du `.env`) |

Tester l'API :

```bash
curl -X POST http://localhost:8000/predict -H "Content-Type: application/json" -d '{"url": "https://secure-account.example.test/verify"}'
curl -X POST http://localhost:8000/train
```

Arrêter : `docker compose down` (les données sont gardées). ⚠️ `docker compose down -v`
supprime toutes les données, les modèles et les prédictions.

### Développement

```bash
uv sync
uv run ruff check .
uv run pytest -q
cd frontend && npm ci && npm test
```

---

## Structure du projet

```text
phishing-detection/
├── config.yaml              # paramètres centralisés (modèle, seuils, monitoring)
├── docker-compose.yml       # lance toute la plateforme
├── notebooks/               # EDA et comparaisons (modèles, pipelines, transformations)
├── src/phishing_detection/
│   ├── features.py          # features URL, partagées entraînement / API
│   ├── data/                # chargement S3, validation, nettoyage
│   ├── training/            # entraînement, enregistrement MLflow, promotion
│   ├── inference/           # API FastAPI
│   └── monitoring/          # dérive et réentraînement
├── frontend/                # application React
├── docker/                  # Dockerfiles
├── monitoring/grafana/      # tableau de bord et alertes
├── tests/                   # tests unitaires, API et parité
└── docs/                    # carte du modèle, contrats, démo
```
