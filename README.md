# 🛡️ Phishing Detection : plateforme MLOps de détection d'URLs malveillantes

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-0194E2?logo=mlflow&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?logo=grafana&logoColor=white)

> Projet académique MLOps — livraison prévue le **15 décembre 2026**.
> Le modèle apporte une aide à la décision : un verdict « légitime » ne garantit pas la sûreté du lien.

## Présentation du projet

Le phishing est l'une des attaques les plus répandues : un faux site imite une banque, un service de
livraison ou une messagerie pour voler des identifiants.

Ce projet construit une **plateforme MLOps complète** qui estime si une URL est **légitime** ✅ ou
**suspecte de phishing** 🎣, à partir de la **seule adresse de l'URL**, sans ouvrir la page.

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

[Schéma vectoriel (SVG)](docs/images/architecture.svg)

<details>
<summary>Version Mermaid du schéma</summary>

```mermaid
flowchart TD
    A["PhiUSIIL v0 + dataset enrichi v1.1"] --> B[("RustFS : données + SHA-256")]
    B --> E["Pipeline scikit-learn : validation, nettoyage, features v2, preprocessing, HGB"]
    C["Jupyter : EDA et sélection"] --> D["config.yaml"]
    D --> E
    E --> F{"Seuils C3 + F1 strictement meilleur si champion comparable ?"}
    F -- oui --> G["MLflow : @champion"]
    F -- non --> G2["MLflow : @challenger"]
    G --> H["FastAPI : ModelManager, predict, history, feedback"]
    G -. artefacts .-> B
    G -. métadonnées .-> J[("PostgreSQL")]
    G2 -. artefacts .-> B
    G2 -. métadonnées .-> J
    I["React : analyse, explications, historique"] <--> H
    H <-->|predictions masquées / feedback| J
    B -->|référence v0 en cache| K["Evidently : service drift"]
    J <-->|features / scores de dérive| K
    J --> L["Grafana : dashboard et alerte"]
    K -->|rapport HTML| R["reports/drift_report.html"]
    K -. dérive ≥ 30 %, pause 1 h .-> E
```

</details>

| Bloc | Rôle |
|---|---|
| **Init + RustFS (S3)** | Télécharge et contrôle les datasets, initialise les buckets et le premier champion |
| **Jupyter / config.yaml** | Exploration, choix des features et du modèle, configuration centralisée |
| **scikit-learn** | Validation, nettoyage, features partagées, preprocessing ajusté sur le train et entraînement |
| **MLflow** | Runs, métriques, paramètres, artefacts S3 et registre des versions avec métadonnées PostgreSQL |
| **FastAPI** | Chargement du champion, contrôle de compatibilité v2, rechargement périodique, inférence et persistance |
| **React** | Saisie d'une URL, verdict, probabilité, explications, historique et signalement |
| **PostgreSQL** | Tables `predictions`, `feedback` et `drift` ; base séparée pour MLflow |
| **Evidently / Grafana** | Calcul de dérive, rapport HTML, tableau de bord et alerte ; le service drift déclenche le réentraînement |

---

## Jeu de données

[**PhiUSIIL Phishing URL Dataset**](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset)
(UCI #967) : environ **235 000 URLs** étiquetées légitimes ou phishing.

⚠️ **Choix important :** une partie des colonnes du dataset est calculée à partir du **contenu HTML** de la
page. Ces colonnes sont **exclues**, car elles ne sont pas disponibles quand l'API reçoit une simple URL :
les garder donnerait un score excellent sur le papier, mais un modèle inutilisable en production.
Le modèle n'utilise donc que des **features calculées à partir de l'URL**, via un module partagé
`features.py`, identique à l'entraînement et dans l'API (vérifié par un test de parité).

Pour réduire les biais de PhiUSIIL, le modèle servi utilise le **dataset enrichi v1.1.0**
avec **373 817 URLs** issues de PhiUSIIL, OWS, ISCX-URL2016 et LegitPhish v2.

| Partition | URLs | Utilisation |
|---|---:|---|
| Train | 223 563 | Apprentissage et preprocessing |
| Validation | 77 117 | Évaluation et comparaison des versions |
| Test réservé | 73 137 | Évaluation finale, hors sélection et entraînement |

Les 153 342 URLs de phishing (label 0) et 220 475 URLs légitimes (label 1) sont réparties
par groupe de domaines : aucun groupe ne traverse les partitions. Les URLs contenant des données
personnelles détectées sont filtrées. La [release v1.1.0](https://github.com/LindaBOUKHIT/phishing-detection/releases/tag/dataset-v1.1.0)
fournit le fichier et son empreinte SHA-256. Voir la [construction du dataset](docs/dataset_v1.md)
et les [sources et droits](docs/dataset_licenses.md), notamment la vérification de provenance
ISCX encore à finaliser.

Les données ne sont pas versionnées dans Git (`data/` est ignoré) ; elles sont stockées sur S3.

---

## Pipeline d'entraînement

Le modèle retenu est **HistGradientBoostingClassifier** (TICKET-56), avec 100 itérations,
une vitesse d'apprentissage de 0,1, 31 feuilles maximum, `early_stopping=False` et seed 42.

1. **Validation et nettoyage** des données ; sur v1, les partitions sont conservées et le nettoyage s'applique au train.
2. **Extraction des 12 features lexicales v2** avec `features.py` (longueur, points, sous-domaines, TLD, paramètres, tirets, chiffres, caractères spéciaux, entropie, mots suspects). La feature `is_https` a été retirée pour réduire le biais des sources.
3. **Preprocessing et entraînement** : `StandardScaler` et classifieur dans le même pipeline, ajustés sur le train uniquement.
4. **Évaluation et promotion** sur la validation v1 : accuracy ≥ 0,80 et F1 phishing ≥ 0,75, puis comparaison du F1 avec le champion compatible, sur les mêmes données. À égalité ou si le candidat est moins bon, il reste `@challenger`. Sans champion comparable, les seuils suffisent.
5. **Traçabilité** : métriques, paramètres, empreinte des données, configuration, commit et version des features enregistrés dans MLflow. Le test réservé ne décide pas de la promotion.

Voir la [comparaison des modèles](docs/ticket56/conclusion.md) et [les résultats TICKET-56](docs/ticket56/comparison.json).

---

## Fonctionnalités de l'application

- **Analyse d'une URL** : verdict (`phishing` / `legitimate`) et probabilité de phishing. Au seuil
  de 50 %, la décision est « phishing ».
- **Explications** : jusqu'à trois indices lisibles qui poussent vers le verdict. Pour le gradient
  boosting, l'effet d'une feature est mesuré en la remplaçant par sa médiane du train et en
  comparant les log-odds. Ce ne sont pas des preuves qu'un site est frauduleux.
- **Historique** : les 20 dernières prédictions sont affichées par défaut, avec verdict, probabilité,
  date ; `/history` accepte une limite jusqu'à 100.
- **Retour utilisateur** : le bouton « Le modèle s'est trompé » écrit un signalement dans
  `feedback`. Les retours sont conservés pour une future exploitation ; ils ne sont pas encore
  utilisés comme labels par le réentraînement automatique.
- **Confidentialité** : le modèle calcule ses features sur l'URL complète, mais l'API renvoie et
  stocke une version masquée (e-mails, jetons et autres motifs détectés). Ce filtrage ne constitue
  pas une garantie d'anonymisation exhaustive.
- **Résilience** : l'API vérifie toutes les 30 secondes l'alias `@champion`, valide la compatibilité
  des features et conserve le modèle actif si le rechargement échoue. `/health` expose la version
  du modèle, la version des features et le seuil. En absence de modèle, des erreurs 503 sont renvoyées.

| Endpoint | Description |
|---|---|
| `GET /health` | Disponibilité du modèle et versions |
| `POST /predict` | Analyse, probabilité, explications et identifiant enregistré (ou null si la base est indisponible) |
| `GET /history?limit=20` | Dernières prédictions enregistrées |
| `POST /feedback` | Signalement associé à une prédiction |
| `POST /train` | Lance cleaning, training et validation ; renvoie le statut (`promoted` ou `rejected`), le `run_id` MLflow, les métriques, les seuils et la décision |

`POST /train` (corps optionnel `{"dataset_version": "v1"}`) : le modèle devient `@champion`
seulement s'il atteint les seuils de `config.yaml` **et** bat le champion actuel ; sinon il
reçoit l'alias `@challenger` et le modèle servi ne change pas. Un seul entraînement à la fois
(409 sinon). Si `TRAIN_API_KEY` est défini dans le `.env`, l'en-tête `X-API-Key` est exigé.

### Captures de l'application et de MLflow

Captures réalisées le **12 décembre 2026** avec le frontend, FastAPI et le vrai modèle HGB
entraîné sur la release v1.1.0, enregistré et chargé depuis MLflow. Pour cette reproduction
locale hors Docker, PostgreSQL est remplacé par SQLite et RustFS par le stockage local des
artefacts et la lecture du fichier de données vérifié.

**Analyse d'une adresse légitime** — Wikipédia, avec une probabilité de phishing de 14 % (arrondie).

![Analyse réelle de Wikipédia avec l'explication du verdict](docs/images/application-legitime.png)

**Analyse d'une URL synthétique** — exemple de phishing sur le domaine réservé `.test` (99 %).

![Analyse de phishing avec trois explications](docs/images/application-phishing.png)

<details>
<summary>Historique des prédictions et signalement</summary>

![Historique des analyses dans React](docs/images/application-historique.png)

</details>

**MLflow : run d'entraînement**

![Expérience phishing-detection et run du modèle HGB](docs/images/mlflow-experience.png)

**MLflow : registre des modèles**

![Version 1 du modèle phishing-url-classifier portant l'alias champion](docs/images/mlflow-champion.png)

---

## Monitoring et réentraînement automatique

Le service `drift` calcule toutes les 60 secondes la dérive des 12 features sur les 1 000 dernières
prédictions (minimum 30), en comparant leur distribution à une référence de 5 000 URLs.
**La référence actuelle provient de PhiUSIIL v0**, même si le champion est entraîné sur v1.1 ;
son alignement sur la partition train du dataset enrichi est une amélioration à prévoir.

- Evidently produit le rapport `reports/drift_report.html` et inscrit les scores dans la table `drift`.
- Grafana lit PostgreSQL et affiche le volume, la part de prédictions phishing et la dérive ;
  l'alerte est visible dans Grafana lorsque la part de features en dérive atteint 30 %.
- En cas de dérive, le service lance `register()` sur v1 si le réentraînement est activé et
  qu'au moins 1 h s'est écoulée (`retrain_cooldown_hours`) depuis le dernier réentraînement déclenché par la dérive.
  Le candidat est évalué selon les mêmes critères que le champion. Le modèle en production
  ne change que si une nouvelle version est promue.
- Une dérive n'est pas une mesure de la précision en production : les retours utilisateurs
  ne sont pas encore intégrés au train, et le réentraînement reprend les mêmes données.

Pour simuler une dérive **dans une base de démonstration isolée**, une fois la plateforme prête :

```bash
docker compose exec drift uv run --no-sync python -m phishing_detection.monitoring.simulate --predictions 300 --drift
```

Attendre un calcul et l'évaluation de l'alerte. Ces lignes de simulation sont enregistrées en base ;
ne pas exécuter cette commande sur un historique réel. Voir le [guide du monitoring](monitoring/README.md).

---

## Résultats

### Dataset de référence (v1.1.0, 12 features v2)

Reproduction locale le 12 décembre 2026 à partir de la release vérifiée par SHA-256,
avec le pipeline de `dev` au commit [69d41e3](https://github.com/LindaBOUKHIT/phishing-detection/commit/69d41e3172db196bf098e708c24d3fe4a4d939f7).
Le modèle a été enregistré puis rechargé depuis MLflow ; le test réservé a été évalué
séparément, sans influencer la sélection ou la promotion.

| Métrique | Validation (77 117) | Test réservé (73 137) | Seuil C3 |
|---|---:|---:|---:|
| Accuracy | 86,99 % | 87,63 % | 80 % |
| F1 phishing | 82,47 % | 84,53 % | 75 % |
| Précision phishing | 88,63 % | 92,48 % | — |
| Rappel phishing | 77,11 % | 77,83 % | — |

Les seuils sont atteints sur la validation. Les scores de test reproduisent ceux annoncés dans
la [PR #58 (TICKET-94)](https://github.com/LindaBOUKHIT/phishing-detection/pull/58).
La classe positive de ces métriques est le phishing (label 0).

Le découpage des 73 137 URLs du test réservé par source montre des écarts de performance :

| Source | URLs test | Phishing | Accuracy | F1 phishing |
|---|---:|---:|---:|---:|
| PhiUSIIL | 46 418 | 19 583 | 87,13 % | 82,65 % |
| OWS | 15 379 | 5 251 | 80,49 % | 70,43 % |
| LegitPhish | 6 973 | 6 921 | 99,18 % | 99,59 % |
| ISCX | 4 367 | 0 | 99,63 % | — |

Le F1 phishing n'est pas interprétable pour ISCX (aucun phishing dans son test). Le score
LegitPhish doit être lu avec prudence : cette partition est presque entièrement composée
d'URLs de phishing. Il s'agit de données de test réservées de la release, pas d'un test externe.

### Essai sur des adresses web réelles

Les adresses publiques légitimes ci-dessous ont été soumises **en texte à `POST /predict`**,
sans visiter les sites, avec le champion v2 (version MLflow 1 de la reproduction locale).
Il s'agit d'un contrôle qualitatif réduit, non représentatif et non d'un benchmark indépendant
de phishing récent. Les sept URLs exactes sont absentes de la release ; le groupe de domaines
Wikipédia est présent dans le train, les cinq autres groupes sont absents.

| URL | Attendu | Verdict du modèle | Probabilité de phishing |
|---|---|---|---:|
| `https://www.wikipedia.org` | Légitime | Légitime | 13,73 % |
| `https://fr.wikipedia.org/wiki/Hameçonnage` | Légitime | Phishing (faux positif) | 70,14 % |
| `https://www.impots.gouv.fr/accueil` | Légitime | Phishing (faux positif) | 65,64 % |
| `https://www.service-public.fr/` | Légitime | Phishing (faux positif) | 65,98 % |
| `https://www.cnil.fr/fr` | Légitime | Légitime | 38,83 % |
| `https://www.ameli.fr/assure` | Légitime | Phishing (faux positif) | 71,03 % |
| `https://www.univ-catholille.fr/` | Légitime | Phishing (faux positif) | 55,40 % |

Sur ces sept exemples légitimes, deux sont classés correctement et cinq sont des faux positifs.
Le biais observé sur les URLs légitimes comportant un chemin subsiste : le score de test global
ne garantit pas de bonnes prédictions sur toutes les familles de sites.
L'évaluation externe équilibrée sur des URLs récentes, avec labels vérifiés (TICKET-79),
reste à intégrer ; aucun score externe non mesuré n'est annoncé.

### Carte du modèle et limites

La [carte du modèle](https://github.com/LindaBOUKHIT/phishing-detection/blob/73adc6dda876f49a578db1b0ff6d87d357a2a17e/docs/model_card.md)
(TICKET-80, [PR #55](https://github.com/LindaBOUKHIT/phishing-detection/pull/55) en cours de revue)
détaille les sources, les features, le choix du modèle, les métriques et ses limites.
Ce classifieur exploite uniquement le texte d'une URL : pas de réputation, de navigation, de
contenu de page ni de suivi des redirections.

---

## Installation et lancement

Prérequis : **Docker Desktop** (avec Docker Compose) et **Git**. **uv** n'est utile que pour développer.

### 1. Récupérer le projet

```bash
git clone https://github.com/LindaBOUKHIT/phishing-detection.git
cd phishing-detection
cp .env.example .env
```

Sous PowerShell : `Copy-Item .env.example .env`. Ne jamais commiter `.env`.
Pour un usage hors de la machine locale, remplacer les mots de passe de démonstration.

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

Le premier lancement nécessite un accès réseau et peut prendre plusieurs minutes (le téléchargement
UCI peut être lent). Pour suivre ce qui se passe :

```bash
docker compose logs -f init
```

Sur une installation neuve, la ligne attendue est `Version 1 enregistrée, champion : True`.
Vérifier `docker compose ps` (service init terminé avec code 0) puis `GET /health`.
Aux lancements suivants, init réutilise les données et le champion existants.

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
curl -X POST http://localhost:8000/predict -H "Content-Type: application/json" -d '{"url": "https://secure-account.example.test/verify"}'
```

Pour lancer un entraînement (environ 1 à 2 minutes) :

```bash
curl -X POST http://localhost:8000/train -H "Content-Type: application/json" -d '{"dataset_version": "v1"}'
```

### Arrêter

```bash
docker compose down      # arrête tout, les volumes persistants sont gardés
```

⚠️ `docker compose down -v` supprime les volumes (données, modèles, prédictions). À réserver
à une installation de démonstration jetable ; ne pas l’exécuter sur des données à conserver.

### Développement local

```bash
uv sync                 # installer les dépendances
uv run ruff check .     # lint
uv run pytest -q        # tests
cd frontend
npm ci
npm run lint
npm test
npm run build
```

Vérification du 12/12/2026 sur dev : Ruff OK, 450 tests Python réussis (3 ignorés),
37 tests frontend réussis, lint et build frontend OK. La stack Docker reste à valider
sur une machine disposant de Docker.

---

## Équipe

Projet réalisé en Scrum (3 sprints, du 3 au 15 décembre 2026), suivi dans Jira.

| Membre | Rôle | Principales contributions |
|--------|------|---------------------------|
| Linda Boukhit | Scrum Master, Ops / MLOps | Organisation et contrats, Docker Compose, CI GitHub Actions, reproductibilité |
| Nassim Mezzai | Data | Dataset et S3, exploration, dataset enrichi multisource, features URL |
| Bachar Ben Slama | Entraînement | Pipeline d'entraînement, MLflow, comparaison N vs N-1 et promotion `@champion` |
| Ababacar Ndiaye | API | API FastAPI, chargement/rechargement champion, persistance, nettoyage, preprocessing et tests de parité |
| Ibrahima Baldé | Front et monitoring | Interface React, explications, historique, monitoring Evidently et Grafana, tests |

---

## Structure du projet

```text
phishing-detection/
│
├── config.yaml              # paramètres centralisés
├── docker-compose.yml       # lance toute la plateforme
├── notebooks/               # EDA, comparaison des modèles, des pipelines et des transformations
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
