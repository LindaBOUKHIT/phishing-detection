# 🛡️ Phishing Detection : plateforme MLOps de détection d'URLs malveillantes

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-0194E2?logo=mlflow&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?logo=grafana&logoColor=white)

> 🚧 **Projet en cours de réalisation**, livraison prévue le **15 décembre 2026**.

## Présentation du projet

Le phishing est l'une des attaques les plus répandues : un faux site imite une banque, un service de
livraison ou une messagerie pour voler des identifiants.

Ce projet construit une **plateforme MLOps complète** qui détermine si une URL est **légitime** ✅ ou
**frauduleuse** 🎣, à partir de la **seule adresse de l'URL**, sans ouvrir la page.

Au-delà du modèle, l'objectif est de couvrir **tout le cycle de vie d'un modèle en production** :

- 📦 données versionnées et stockées sur S3 ;
- 🔁 pipeline d'entraînement reproductible et testé ;
- 🏆 suivi des expériences et promotion automatique du meilleur modèle (MLflow) ;
- ⚡ API de prédiction et interface web ;
- 📊 monitoring de la dérive des données et réentraînement automatique ;
- 🐳 tout se lance avec une seule commande : `docker compose up`.

---

## Architecture

![Architecture du projet](docs/images/architecture.png)

<details>
<summary>Version texte du schéma</summary>

```mermaid
flowchart LR
    A[(Dataset<br/>PhiUSIIL)] --> B[(S3 / RustFS)]
    B --> C[Jupyter<br/>exploration]
    C --> D[config.yaml]
    D --> E[Pipeline scikit-learn<br/>validation → nettoyage →<br/>preprocessing → entraînement]
    E --> F{N meilleur<br/>que N-1 ?}
    F -- oui --> G[(MLflow<br/>registry @champion)]
    G --> H[FastAPI<br/>/predict]
    H --> I[React]
    H --> J[(PostgreSQL<br/>prédictions)]
    J --> K[Evidently<br/>calcul de la dérive]
    K --> L[Grafana<br/>tableau de bord + alerte]
    L -- dérive détectée --> E
```

</details>

| Étape | Rôle |
|-------|------|
| **S3 (RustFS)** | Stockage du dataset, versionné par hash |
| **Jupyter** | Exploration, détection des fuites de données, comparaison des modèles |
| **config.yaml** | Paramètres centralisés : chemins, features, seuils, hyperparamètres |
| **Pipeline scikit-learn** | Validation → nettoyage → preprocessing → entraînement → comparaison N vs N-1 |
| **MLflow** | Suivi des expériences, registre des modèles, alias `@champion` |
| **FastAPI** | Charge le modèle `@champion` et expose `/predict`, `/history`, `/feedback` |
| **React** | Interface : saisie d'une URL, verdict, explications, historique |
| **PostgreSQL** | Stockage des prédictions et des retours utilisateurs |
| **Evidently + Grafana** | Détection de la dérive, tableau de bord, alerte → réentraînement |

---

## Jeu de données

[**PhiUSIIL Phishing URL Dataset**](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset)
(UCI #967) : environ **235 000 URLs** étiquetées légitimes ou phishing.

⚠️ **Choix important :** une partie des colonnes du dataset est calculée à partir du **contenu HTML** de la
page. Ces colonnes sont **exclues**, car elles ne sont pas disponibles quand l'API reçoit une simple URL :
les garder donnerait un score excellent sur le papier, mais un modèle inutilisable en production.
Le modèle n'utilise donc que des **features calculées à partir de l'URL**, via un module partagé
`features.py`, identique à l'entraînement et dans l'API (vérifié par un test de parité).

Pour réduire les biais de PhiUSIIL, un **dataset enrichi** (v1.1, environ 374 000 URLs issues de 4 sources)
est aussi construit : découpage train / validation / test par groupe de domaines, et suppression des URLs
contenant des données personnelles. Il est publié dans une
[Release GitHub](https://github.com/LindaBOUKHIT/phishing-detection/releases/tag/dataset-v1.1.0)
avec son empreinte SHA-256 et les licences des sources.

Les données ne sont pas versionnées dans git (`data/` est dans le `.gitignore`) : elles sont stockées sur S3.

---

## Pipeline d'entraînement

1. **Validation** : schéma, valeurs manquantes, types (refus d'entraîner sur des données invalides) ;
2. **Nettoyage** et **preprocessing** ;
3. **Entraînement** du modèle choisi après comparaison en notebook ;
4. **Comparaison N vs N-1** : le nouveau modèle n'est promu `@champion` que s'il dépasse l'ancien
   **et** les seuils minimaux (**accuracy ≥ 0,80**, **F1 ≥ 0,75**) ;
5. **Reproductibilité** : seed, hash des données, configuration et commit enregistrés dans chaque run MLflow.

---

## Fonctionnalités

- 🔍 **Prédiction en temps réel** d'une URL, avec un niveau de confiance
- 💡 **Explications** : les 3 indices qui ont le plus pesé dans la décision
- 🕓 **Historique** des dernières prédictions
- 🙋 **Retour utilisateur** (« le modèle s'est trompé »), réutilisé au réentraînement
- 📊 **Monitoring** : tableau de bord Grafana et alerte de dérive
- 🔁 **Réentraînement automatique** quand la dérive est détectée
- 🌍 **Évaluation sur des URLs récentes et réelles**, en dehors du dataset
- 📄 **[Carte du modèle](docs/model_card.md)** : données, métriques, limites et biais connus

---

## Résultats

> À venir : les métriques finales (accuracy, précision, rappel, F1) sur le jeu de test et sur des URLs
> réelles récentes seront publiées ici, avec la carte du modèle.

---

## Installation et lancement

Prérequis : **Docker Desktop** (avec Docker Compose) et **Git**. **uv** n'est utile que pour développer.

### 1. Récupérer le projet

```bash
git clone https://github.com/LindaBOUKHIT/phishing-detection.git
cd phishing-detection
cp .env.example .env
```

Les valeurs de `.env.example` fonctionnent telles quelles en local. Si le port 5432 est déjà utilisé sur votre
machine (un PostgreSQL installé, par exemple), changez `POSTGRES_PORT` dans `.env`.

### 2. Lancer la plateforme

```bash
docker compose up -d --build
```

Au premier lancement, le service `init` prépare tout seul la plateforme, avant le démarrage de l'API :

- il télécharge PhiUSIIL depuis l'UCI et le dataset enrichi depuis la
  [Release GitHub](https://github.com/LindaBOUKHIT/phishing-detection/releases/tag/dataset-v1.1.0),
  vérifie leur empreinte SHA-256 et les envoie dans RustFS ;
- il entraîne le premier modèle (gradient boosting, dataset v1.1, features v2) et l'enregistre
  dans MLflow avec l'alias `@champion`.

Cela prend quelques minutes. Pour suivre ce qui se passe :

```bash
docker compose logs -f init
```

La dernière ligne doit afficher `Version 1 enregistrée, champion : True`. Aux lancements suivants, `init` voit
que tout existe déjà et ne refait rien.

### 3. Ouvrir l'application

| Service | Adresse | Identifiants |
|---------|---------|--------------|
| Application | http://localhost:8080 | |
| API (documentation) | http://localhost:8000/docs | |
| MLflow | http://localhost:5000 | |
| Grafana | http://localhost:3000 | `GF_SECURITY_ADMIN_USER` / `GF_SECURITY_ADMIN_PASSWORD` du `.env` |
| RustFS (console S3) | http://localhost:9001 | `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` du `.env` |

Pour tester l'API sans l'interface :

```bash
curl -X POST http://localhost:8000/predict -H "Content-Type: application/json" -d '{"url": "http://paypa1-secure-login.com/verify"}'
```

### Arrêter

```bash
docker compose down      # arrête tout, les données sont gardées
docker compose down -v   # arrête tout et efface les données (dataset, modèles, prédictions)
```

### Développement local

```bash
uv sync                 # installer les dépendances
uv run ruff check .     # lint
uv run pytest -q        # tests
```

---

## Équipe

Projet réalisé en Scrum (3 sprints, du 3 au 15 décembre 2026), suivi dans Jira.

| Membre | Rôle | Principales contributions |
|--------|------|---------------------------|
| Linda Boukhit | Scrum Master, Ops / MLOps | Organisation et contrats, Docker Compose, CI GitHub Actions, reproductibilité |
| Nassim Mezzai | Data | Dataset et S3, exploration, dataset enrichi multisource, features URL |
| Bachar Ben Slama | Entraînement | Pipeline d'entraînement, MLflow, comparaison N vs N-1 et promotion `@champion` |
| Ababacar Ndiaye | API | API FastAPI, nettoyage et preprocessing des données |
| Ibrahima Baldé | Front et monitoring | Interface React, explications, historique, monitoring Evidently et Grafana, tests |

---

## Structure du projet

```text
phishing-detection/
│
├── config.yaml              # paramètres centralisés
├── docker-compose.yml       # lance toute la plateforme
├── notebooks/               # EDA, baseline, comparaison des modèles
├── src/phishing_detection/
│   ├── features.py          # features URL (partagées entraînement / inférence)
│   ├── data/                # chargement S3, validation, nettoyage
│   ├── training/            # entraînement, enregistrement MLflow, promotion @champion
│   ├── inference/           # API FastAPI, chargement du modèle
│   └── monitoring/          # calcul de la dérive (Evidently)
├── frontend/                # application React (Vite + TypeScript)
├── docker/                  # Dockerfiles (API, front, MLflow) et init PostgreSQL
├── monitoring/grafana/      # tableaux de bord et alertes
├── tests/                   # tests unitaires, API et parité
└── docs/                    # contrats entre les blocs, carte du modèle
```

---

## Technologies utilisées

| Domaine | Outils |
|---------|--------|
| Données & ML | Python 3.12, Pandas, scikit-learn, Jupyter |
| MLOps | MLflow (tracking + registry), RustFS (S3), Evidently, Grafana |
| Backend | FastAPI, Pydantic, PostgreSQL |
| Frontend | React, Vite, TypeScript |
| Qualité | uv, ruff, pytest, pre-commit, GitHub Actions |
| Déploiement | Docker, Docker Compose |
| Organisation | Scrum (3 sprints), Jira |
