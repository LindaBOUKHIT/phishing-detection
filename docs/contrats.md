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

**Version 1 (sprint 2, TICKET-54)** : liste définitive choisie par Nassim après l'EDA (TICKET-53).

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
    { "feature": "is_https", "message": "L'URL n'utilise pas de connexion sécurisée (HTTPS)" },
    { "feature": "num_hyphens", "message": "L'URL contient des tirets (2), fréquents dans les faux domaines" }
  ]
}
```
- `label` vaut `"phishing"` ou `"legitimate"` (en texte, pour éviter toute confusion avec le 0/1 du dataset).
- `explanations` (TICKET-72) : **jusqu'à 3** éléments `{ "feature", "message" }`, de la plus forte à la
  plus faible influence, qui expliquent **le verdict rendu** (pourquoi phishing, ou pourquoi légitime).
  - Calcul (`inference/explain.py`) : pour un modèle linéaire, contribution = coefficient × valeur
    transformée par le pipeline. Avec un `StandardScaler`, c'est l'écart à l'URL moyenne du train.
  - `feature` est un nom de `FEATURE_NAMES` (C2) ; `message` est une phrase lisible en français.
  - Liste **vide** si le modèle n'a pas de coefficients (ex. `DummyClassifier`) ou si le calcul échoue :
    une explication ne fait jamais échouer une prédiction.

- Chaque appel est enregistré dans la table `predictions` (C6, TICKET-47) : `prediction_id` est
  son `id`. Il vaut `null` seulement si la base est indisponible (la prédiction n'est alors pas
  enregistrée, et le front masque le bouton de retour).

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
    url            TEXT        NOT NULL,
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
