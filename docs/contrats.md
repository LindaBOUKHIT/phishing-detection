# Contrats entre les blocs

> **Version 0 : proposition à valider ensemble à la réunion de lancement (TICKET-34, 3 décembre).**
> Les points marqués **❓ À décider** sont à trancher pendant la réunion.

## Pourquoi ces contrats ?

Chaque bloc du schéma dépend d'un autre : l'API a besoin du modèle, le modèle a besoin des features,
React a besoin de l'API… Si on attend que le bloc précédent soit fini, personne n'avance.

On fixe donc **dès le premier jour** le format de ce que chaque bloc donne aux autres. Ensuite, chacun
peut travailler avec un **faux** (une version simplifiée qui respecte le format), remplacé par le vrai
au fil du sprint 1.

| Contrat | Sujet | Produit par | Utilisé par | Faux en attendant |
|---------|-------|-------------|-------------|-------------------|
| **C1** | Données sur S3 | Nassim | Nassim, Bachar | CSV brut téléchargé depuis l'UCI |
| **C2** | Features URL (`features.py`) | Nassim | Bachar, Ababacar | 3 features simples |
| **C3** | `config.yaml` | Linda | Tous | Fichier avec valeurs par défaut |
| **C4** | Modèle MLflow | Bachar | Ababacar | `DummyClassifier` enregistré en `@champion` |
| **C5** | API (JSON) | Ababacar | Ibrahima | Réponse écrite en dur côté React |
| **C6** | Tables PostgreSQL | Ababacar | Ibrahima, Bachar | Tables vides avec le bon schéma |

**Règle :** un contrat ne change que par une PR qui modifie ce fichier, relue par **tous ceux qui l'utilisent**.

---

## C1 : Données sur S3

| Élément | Valeur |
|---------|--------|
| Stockage | RustFS (compatible S3), lancé par le compose |
| Bucket | `phishing-data` |
| Fichier brut | `raw/PhiUSIIL_Phishing_URL_Dataset.csv` |
| Empreinte | `raw/PhiUSIIL_Phishing_URL_Dataset.csv.sha256` (hash SHA-256 du CSV) |
| Colonne d'entrée | `URL` (texte) |
| Colonne cible | `label` : **1 = légitime, 0 = phishing** (convention du dataset, à vérifier par Nassim) |

- Le hash est enregistré dans chaque run MLflow : on sait toujours sur quelles données un modèle a été entraîné.
- Les identifiants RustFS viennent de `.env`, jamais du code.

**❓ À décider :** garde-t-on un jeu de test fixe sur S3 (`processed/test.csv`), pour que toutes les
comparaisons N vs N-1 se fassent sur le même test ? *Proposition : oui.*

---

### Extension C1 v1 (TICKET-53, à relire)

Le C1 brut reste disponible et inchangé. Le profil explicite `v1` de `config.yaml`
charge la révision v1.1.0 : `processed/v1.1/partitions.csv.gz` et son sidecar `.sha256`.
Les colonnes sont `URL, label, source, group, split` ; 373 817 lignes, partitions
train 223 563, validation 77 117, test 73 137. La convention des labels ne change pas.
Les groupes sont disjoints entre partitions. Aucun nouveau split aléatoire sur v1.
La sélection et le tuning utilisent train/validation ; le test est réservé.
Le manifeste contient les quatre SHA-256 sources, les versions et le SHA-256 du CSV canonique.
La reconstruction et l'audit des droits sont décrits dans `docs/dataset_v1.md` et
`docs/dataset_licenses.md`. Publication seulement après contrôle de la référence EDA et des droits.

## C2 : Features URL (`features.py`)

**Emplacement :** `src/phishing_detection/features.py`, **le même fichier** pour l'entraînement et pour l'API.

```python
def compute_features(url: str) -> dict[str, float]:
    """Calcule les features d'une URL, sans accès réseau et sans ouvrir la page."""


FEATURE_NAMES: list[str]  # ordre fixe des features, utilisé par le pipeline et l'API
```

**Règles :**
- uniquement des features calculables **à partir du texte de l'URL** ;
- **aucun accès réseau** (pas de requête HTTP, pas de DNS, pas de WHOIS) ;
- toujours les mêmes clés, dans l'ordre de `FEATURE_NAMES`, même pour une URL bizarre (jamais d'exception
  sur une URL mal formée : on renvoie des valeurs par défaut).

**Version 0 (sprint 1)**, pour que tout le monde puisse brancher :

| Feature | Type | Description |
|---------|------|-------------|
| `url_length` | int | nombre de caractères de l'URL |
| `num_dots` | int | nombre de points |
| `is_https` | int (0/1) | l'URL commence par `https://` |

**Version 2 (sprint 3, TICKET-93)** : la v1 sans `is_https` (12 features), `FEATURE_VERSION = "v2"`.
Raison : dans nos sources, presque tous les sites légitimes sont en https (LegitPhish 99 %, PhiUSIIL 100 %)
et les phishing surtout en http (LegitPhish 5 % en https). Le modèle apprenait « https = site sûr », alors
qu'en vrai la plupart des sites de phishing sont en https. Sans `is_https`, le gradient boosting fait encore
accuracy 0,868 et F1 0,823 sur la validation v1. Un modèle entraîné en v1 (13 features) n'est pas compatible
avec la v2 : il faut le réentraîner.

Ordre exact de `FEATURE_NAMES` v2 (12 features) :

```python
FEATURE_NAMES = [
    "url_length",
    "num_dots",
    "num_subdomains",
    "tld_length",
    "tld_is_com",
    "tld_is_two_letters",
    "query_length",
    "num_hyphens",
    "num_digits",
    "special_char_ratio",
    "url_entropy",
    "num_suspicious_words",
]
```

Les définitions sont celles de la v1 ci-dessous, sans la ligne `is_https`.

**Version 1 (sprint 2, TICKET-54, remplacée par la v2)** :
Selection multisource du TICKET-53.
A relire par Bachar et Ababacar.

Ordre exact de `FEATURE_NAMES` v1 (13 features) :

```python
FEATURE_NAMES = [
    "url_length",
    "num_dots",
    "is_https",
    "num_subdomains",
    "tld_length",
    "tld_is_com",
    "tld_is_two_letters",
    "query_length",
    "num_hyphens",
    "num_digits",
    "special_char_ratio",
    "url_entropy",
    "num_suspicious_words",
]
```

| Feature | Type | Définition | Justification |
|---|---|---|---|
| `url_length` | int | len(URL brute) | Une longueur inhabituelle peut masquer la destination. |
| `num_dots` | int | Nombre de points dans URL brute | Les points peuvent signaler une structure complexe. |
| `is_https` | int (0/1) | URL brute commence exactement par https:// | Le protocole peut distinguer des modes de diffusion sans garantir la légitimité. |
| `num_subdomains` | int | Nombre de labels de sous-domaines PSL, www compris ; repli max(labels-2,0) | Les sous-domaines peuvent imiter une autre identité. |
| `tld_length` | int | Longueur du dernier label DNS si hôte non-IP avec point | La structure de l’extension peut apporter un signal lexical. |
| `tld_is_com` | int (0/1) | Dernier label DNS égal à com | Une catégorie TLD fixe peut distinguer les distributions sans fréquence apprise. |
| `tld_is_two_letters` | int (0/1) | Dernier label DNS constitué de deux lettres ASCII | Les extensions de deux lettres peuvent refléter des distributions différentes. |
| `query_length` | int | Longueur de urlsplit.query (0 si parsing échoué) | Les paramètres longs peuvent transporter des identifiants. |
| `num_hyphens` | int | Nombre de tirets dans URL brute | Les tirets permettent de combiner des mots ressemblant à des marques. |
| `num_digits` | int | Nombre de caractères Unicode isdigit() | Les chiffres peuvent caractériser les identifiants et domaines générés. |
| `special_char_ratio` | float | num_special_chars / max(len(URL),1) | La densité de caractères spéciaux normalise la complexité. |
| `url_entropy` | float | Entropie de Shannon -somme(p*log2(p)) sur URL brute ; 0 si vide | Une chaîne atypiquement aléatoire peut indiquer une génération automatique. |
| `num_suspicious_words` | int | Nombre de mots distincts de la liste fixe présents dans URL.casefold() | Le vocabulaire peut évoquer une demande de connexion ou de paiement. |

**Conventions communes v1 :**
- URL brute non modifiée pour les comptages ; `is_https` sensible à la casse, comme v0.
- Parsing par `urllib.parse.urlsplit` ; ajouter `//` uniquement au parsing si pas de schéma `...://` ni de `//` initial. Hôte en minuscules sans point terminal ; les mesures d’hôte sont nulles si absent/invalide. Hôte DNS validé après IDNA, labels ASCII alphanumériques/tirets sans tiret initial/final. Port invalide : 0. Parsing impossible : chemin et requête vides. Les mesures lexicales restent calculables.
- Sous-domaines et groupement : snapshot hors ligne de `tldextract` 5.4.0, suffixes privés inclus (`suffix_list_urls=()`, `cache_dir=None`, `fallback_to_snapshot=True`, `include_psl_private_domains=True`). Suffixe inconnu : deux derniers labels pour le groupe, max(labels-2,0) sous-domaines. IP littérale via `ipaddress` : aucun sous-domaine ni TLD. TLD = dernier label DNS IDNA, pas le suffixe public entier.
- Comptage Unicode Python ; ratios sur max(longueur URL brute,1). Aucun décodage des séquences %HH. Toutes les valeurs numériques sont finies ; ordre et clés fixes.
- Liste des mots suspects (si retenue) : `login`, `signin`, `verify`, `secure`, `account`, `update`, `password`, `confirm`, `wallet`, `payment`, `support`, `bank`.
- Exclusions maintenues : HTML/réseau, identifiant, `Domain`/`TLD` bruts, statistiques précalculées `URLSimilarityIndex`, `TLDLegitimateProb`, `URLCharProb`, et `CharContinuationRate` (convention non validée).

**Resultats exploratoires historiques (avant filtrage) :**
- Notebook 02 : reference PhiUSIIL et identification du biais.
- Notebook 03 : correction du biais avec quatre sources.
- Configuration C : PhiUSIIL, ISCX, LegitPhish et OWS.
- 377088 URL uniques ; aucune fuite de groupe detectee.
- Selection parmi 29 candidates : 13 features retenues.
- Macro-F1 pondere : 0.85811.
- ROC-AUC ponderee : 0.94031.
- Rappel phishing : 0.84207.
- Taux de faux positifs pondere : 0.12578.
- Test reserve : 73725 URL, non evaluees.

**Limites :**
- Biais de provenance et de periode encore possibles.
- Selection effectuee sur la validation.
- Labels externes et licences a confirmer.
- Evaluation externe recente requise au TICKET-79.

**Reproductibilite :**
- Seed : 42
- SHA-256 des partitions : 22abece4c19a0b983e17f2a016f8fa8dab9d9c504dbbeb85430f5e41abb4cd13
- tldextract : 5.4.0
- Reproduire les partitions au TICKET-56.

**Colonnes du dataset exclues** (calculées à partir du **contenu HTML** de la page, donc indisponibles
quand l'API reçoit une simple URL) : `LineOfCode`, `LargestLineLength`, `HasTitle`, `Title`,
`DomainTitleMatchScore`, `URLTitleMatchScore`, `HasFavicon`, `Robots`, `IsResponsive`, `NoOfURLRedirect`,
`NoOfSelfRedirect`, `HasDescription`, `NoOfPopup`, `NoOfiFrame`, `HasExternalFormSubmit`, `HasSocialNet`,
`HasSubmitButton`, `HasHiddenFields`, `HasPasswordField`, `Bank`, `Pay`, `Crypto`, `HasCopyrightInfo`,
`NoOfImage`, `NoOfCSS`, `NoOfJS`, `NoOfSelfRef`, `NoOfEmptyRef`, `NoOfExternalRef`.
*Liste à confirmer par Nassim dans TICKET-41.*

**À surveiller dans l'EDA :** `URLSimilarityIndex`, `TLDLegitimateProb` et `URLCharProb` sont calculées
à partir de statistiques sur tout le dataset. Les recalculer nous-mêmes dans `features.py` ou les exclure,
mais **ne pas** les reprendre telles quelles.

---

## C3 : `config.yaml`

Un seul fichier à la racine du repo. **Aucun secret dedans** : mots de passe et clés vont dans `.env`
(modèle : `.env.example`).

```yaml
data:
  bucket: phishing-data
  raw_key: raw/PhiUSIIL_Phishing_URL_Dataset.csv
  target: label
  test_size: 0.2
  random_state: 42

validation:
  required_columns: [URL, label]
  max_missing_ratio: 0.0

cleaning:
  drop_duplicates: true

model:
  name: logistic_regression      # remplacé au sprint 2 par le modèle retenu
  params: {}

threshold:
  min_accuracy: 0.80
  min_f1: 0.75

mlflow:
  experiment: phishing-detection
  registered_model: phishing-url-classifier
  champion_alias: champion

inference:
  phishing_threshold: 0.5        # proba au-dessus de laquelle on répond "phishing"

monitoring:
  drift_threshold: 0.3           # part de features en dérive qui déclenche l'alerte
```

---

## C4 : Modèle MLflow

| Élément | Valeur |
|---------|--------|
| Nom du modèle enregistré | `phishing-url-classifier` |
| Alias | `@champion` = modèle servi par l'API ; `@challenger` = candidat en cours d'évaluation |
| Format | modèle scikit-learn (`mlflow.sklearn`), **pipeline complet** (preprocessing + modèle) |
| Entrée | DataFrame avec les colonnes de `FEATURE_NAMES` (C2) |
| Sortie | `predict_proba` : probabilité de chaque classe |

**Chaque run enregistre obligatoirement :**
- métriques : `accuracy`, `f1`, `precision`, `recall` (sur le jeu de test) ;
- tags : `data_hash`, `git_commit`, `config_hash`, `feature_version`.

**Promotion :** le nouveau modèle devient `@champion` seulement s'il respecte les seuils de C3
**et** fait mieux que le `@champion` actuel.

---

## C5 : API

Base : `http://localhost:8000`. Documentation automatique : `/docs`.

### `GET /health`
```json
{ "status": "ok", "model_version": "3" }
```

### `POST /predict`
Requête :
```json
{ "url": "http://paypa1-secure-login.com/verify" }
```
Réponse `200` :
```json
{
  "prediction_id": 42,
  "url": "http://paypa1-secure-login.com/verify",
  "label": "phishing",
  "proba_phishing": 0.93,
  "model_version": "3",
  "explanations": [
    { "feature": "num_suspicious_words", "message": "L'URL contient 2 mots souvent utilisés pour piéger (login, verify, account…)" },
    { "feature": "url_length", "message": "L'URL est longue (38 caractères)" },
    { "feature": "num_hyphens", "message": "L'URL contient des tirets (2), fréquents dans les faux domaines" }
  ]
}
```
- `label` vaut `"phishing"` ou `"legitimate"` (en texte, pour éviter toute confusion avec le 0/1 du dataset).
- `explanations` (TICKET-72) : **jusqu'à 3** éléments `{ "feature", "message" }`, de la plus forte à la
  plus faible influence, qui expliquent **le verdict rendu** (pourquoi phishing, ou pourquoi légitime).
  - Calcul (`inference/explain.py`) : pour un modèle linéaire, contribution = coefficient × valeur
    transformée par le pipeline. Avec un `StandardScaler`, c'est l'écart à l'URL moyenne du train.
  - Pour tout autre modèle (gradient boosting, forêt…, TICKET-95) : chaque feature est remplacée par
    sa médiane du train, enregistrée dans le modèle à l'entraînement (attribut `feature_reference_`) ;
    contribution = log-odds de phishing de l'URL − log-odds avec cette feature à la médiane.
  - `feature` est un nom de `FEATURE_NAMES` (C2) ; `message` est une phrase lisible en français.
  - Liste **vide** si le modèle n'a ni coefficients ni médiane enregistrée (ex. `DummyClassifier`,
    modèle entraîné avant TICKET-95), si aucune feature seule ne fait bouger la proba vers le verdict,
    ou si le calcul échoue : une explication ne fait jamais échouer une prédiction.

- Chaque appel est enregistré dans la table `predictions` (C6, TICKET-47) : `prediction_id` est
  son `id`. Il vaut `null` seulement si la base est indisponible (la prédiction n'est alors pas
  enregistrée, et le front masque le bouton de retour).
- **RGPD (TICKET-92)** : le modèle prédit sur l'URL complète, mais l'`url` enregistrée et renvoyée
  (`/predict`, `/history`) est masquée par `mask_url` (`data/privacy.py`) : e-mails, mots de passe,
  jetons, clés, téléphones et paramètres personnels deviennent `***`
  (`?email=jean@mail.com` → `?email=***`), ainsi que les paramètres d'identité (`name`,
  `customer_id`…) et les jetons dans le chemin (`/reset/<jeton>` → `/reset/***`). Si une donnée
  reste détectable (ex. encodée en `%40`), seuls le schéma et l'hôte sont gardés
  (`https://site.com/***`), et si l'hôte lui-même est suspect, l'URL devient `***`. Les features stockées sont
  celles de l'URL complète.

### `GET /history?limit=20` (TICKET-74)
Les dernières prédictions, **de la plus récente à la plus ancienne**, au même format que
`/predict`, avec en plus `created_at`. `limit` : 20 par défaut, entre 1 et 100.
```json
[
  {
    "prediction_id": 42,
    "url": "http://paypa1-secure-login.com/verify",
    "label": "phishing",
    "proba_phishing": 0.93,
    "model_version": "3",
    "explanations": [],
    "created_at": "2026-12-07T14:05:12.345678+01:00"
  }
]
```
- `explanations` y est toujours vide : elles ne sont pas enregistrées, seul `/predict` les renvoie.

### `POST /feedback` (TICKET-74)
Requête :
```json
{ "prediction_id": 42, "correct": false }
```
Réponse `201` (une ligne ajoutée dans la table `feedback`) :
```json
{ "feedback_id": 7, "prediction_id": 42, "correct": false }
```

### Erreurs
| Code | Quand | Corps |
|------|-------|-------|
| `422` | URL absente, vide ou trop longue (> 2 048 caractères) ; `limit` hors de 1–100 ; corps de `/feedback` incomplet | `{ "detail": "..." }` |
| `404` | `/feedback` sur un `prediction_id` qui n'existe pas | `{ "detail": "Prédiction introuvable" }` |
| `503` | aucun modèle `@champion` chargé (`/health`, `/predict`) | `{ "detail": "Modèle indisponible" }` |
| `503` | base PostgreSQL injoignable (`/history`, `/feedback`) | `{ "detail": "Base de données indisponible" }` |

**❓ À décider :** faut-il ajouter `http://` quand l'utilisateur tape une URL sans protocole
(ex. `google.com`) ? *Proposition : oui, dans `features.py`, pour que l'entraînement et l'API fassent pareil.*

---

## C6 : Tables PostgreSQL

```sql
CREATE TABLE predictions (
    id             SERIAL PRIMARY KEY,
    url            TEXT        NOT NULL,   -- URL masquée (TICKET-92), jamais l'URL brute
    features       JSONB       NOT NULL,   -- sortie de compute_features (C2)
    label          TEXT        NOT NULL,   -- 'phishing' ou 'legitimate'
    proba_phishing REAL        NOT NULL,
    model_version  TEXT        NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Sprint 3 (TICKET-74)
CREATE TABLE feedback (
    id            SERIAL PRIMARY KEY,
    prediction_id INTEGER     NOT NULL REFERENCES predictions(id),
    correct       BOOLEAN     NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Sprint 2-3 (TICKET-66, TICKET-76) : résultats d'Evidently, lus par Grafana
CREATE TABLE drift (
    id          SERIAL PRIMARY KEY,
    feature     TEXT        NOT NULL,     -- nom de la feature, ou 'dataset' pour le score global
    drift_score REAL        NOT NULL,
    is_drifted  BOOLEAN     NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

- Les features sont stockées en `JSONB` : Evidently les compare aux données d'entraînement,
  et le réentraînement (TICKET-78) les réutilise.
- Les tables `predictions` et `feedback` sont créées au démarrage de l'API si elles n'existent
  pas ; `drift` est créée par le monitoring. Toutes sont définies une seule fois, dans
  `src/phishing_detection/db.py`, partagé par l'API et le monitoring.

---

## Récapitulatif des décisions à prendre en réunion

1. Jeu de test fixe sur S3 (C1) : oui / non
2. Liste des colonnes exclues et sort des 3 features « statistiques » (C2) : confirmé par Nassim au TICKET-41
3. Ajout automatique de `http://` (C5) : oui / non
4. Seuil de décision `phishing_threshold` à 0,5 (C3) : on garde / on ajuste après l'évaluation
5. Nom du modèle `phishing-url-classifier` (C4) : validé / autre

## Révision v1.1.0 — filtrage de confidentialité

Contrôle local du 8 décembre 2026. Le pool historique de 377 088 URL est conservé
comme référence à accès restreint. Le profil de chargement `v1` désigne désormais
la révision filtrée v1.1.0, stockée sous `processed/v1.1/partitions.csv.gz`.
La clé `processed/v1/` historique n'est pas écrasée ; le profil v0 reste inchangé.

- 3 271 URL retirées par 11 contrôles heuristiques hors ligne, après partitionnement.
- 373 817 URL restantes : 153 342 phishing (0), 220 475 légitimes (1).
- Train : 223 563 ; validation : 77 117 ; test réservé : 73 137.
- Sources : PhiUSIIL 232 337 ; ISCX 35 182 ; OWS 75 977 ; LegitPhish 30 321.
- Aucun doublon, aucune valeur manquante, aucune fuite de groupe entre partitions.
- Les lignes restantes, leurs labels et leurs partitions sont inchangés.
- Second audit : zéro détection selon les mêmes 11 règles ; ce n'est pas une
  certification d'anonymisation. La provenance ISCX reste à confirmer.
- SHA-256 gzip : `41683bbdac48fe7c131a42d73fdc7272c75c82cb51bc7566180945a8532b3eae`. Reconstruction identique au filtrage initial.

### Vérification ciblée de l'EDA après filtrage

Résultats de l'exécution locale rapportée le 8 décembre, sans réexécuter la
sélection par ablation : 29 candidates, seed 42, budget de 30 000 par classe,
validation commune de 30 034 observations et HistGradientBoosting (80 itérations,
15 feuilles maximum, early stopping désactivé). Pondération par source et classe.
Le test n'a pas été utilisé pour le calcul des features ni pour le choix du modèle.

| Configuration | Features | Macro-F1 | AUC | Rappel phishing | FPR | Pire rappel |
|---|---:|---:|---:|---:|---:|---:|
| A - PhiUSIIL - 4 features | 4 | 0.562412 | 0.618422 | 0.997067 | 0.750100 | 0.000000 |
| B - PhiUSIIL + ISCX - 29 features | 29 | 0.730547 | 0.867471 | 0.994733 | 0.500585 | 0.000000 |
| C - 4 sources - 29 features | 29 | 0.836376 | 0.935289 | 0.836800 | 0.164047 | 0.529412 |
| C - 4 sources - 13 features | 13 | 0.844378 | 0.936706 | 0.833133 | 0.144338 | 0.617647 |

| Métrique | Avant | Après | Écart (points de %) |
|---|---:|---:|---:|
| macro_f1 | 0.858107 | 0.844378 | -1.3729 |
| auc | 0.940308 | 0.936706 | -0.3602 |
| recall_phishing | 0.842067 | 0.833133 | -0.8933 |
| false_positive_rate | 0.125779 | 0.144338 | +1.8559 |

Les 13 features sont conservées : elles surpassent les 29 sur le macro-F1,
l'AUC et le FPR de cette validation. Le rappel phishing est légèrement inférieur.
La comparaison avant/après est indicative (échantillons différents) et ne prouve
pas l'optimalité de la sélection. Biais de provenance et de période possibles.
Ces résultats ne sont pas ceux du modèle final TICKET-56.

Les fichiers locaux `eda_filtered_results.csv` et `eda_filtered_comparison.csv`
contiennent les résultats agrégés. L'EDA historique et ses sorties ne sont pas
remplacées par les chiffres de cette vérification ciblée.
