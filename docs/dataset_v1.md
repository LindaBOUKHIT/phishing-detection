# TICKET-53 — reconstruire et publier C1 v1

Ne pas changer le C1 v0 ni publier un fichier de données dans Git.
Les données sont locales au moment de la reconstruction ; aucun site du corpus n'est consulté.
Le notebook 03 conserve les expériences historiques, le module exécutable reconstruit seulement
le dataset (sans réexécuter la sélection des features ou évaluer le test).

## Préparation

Installer `tldextract==5.4.0` dans les dépendances du projet : `uv add "tldextract==5.4.0"`.
Utiliser Python 3.12 et les versions consignées dans le notebook : NumPy 2.5.5,
pandas 3.1.2, scikit-learn 1.9.1, tldextract 5.4.0. Le script refuse des versions divergentes.
Les fichiers sources sont obtenus via les liens de `dataset_licenses.md`. L'arborescence attendue
sous `--data-dir` est :

```
PhiUSIIL_Phishing_URL_Dataset.csv
external/iscx_benign.csv
external/OWS_URL_DS.csv
external/url_features_extracted1.csv
```

Chaque fichier est vérifié contre le SHA-256 observé lors de l'EDA, avant parsing.
ISCX CompPhish ne participe pas à v1.

## Reconstruire sans publier

```powershell
uv run --locked python -m phishing_detection.data.rebuild_v1 --data-dir "$repo/data" --out "$repo/data/ticket53_v1" --reference "$repo/data/ticket53_bias/partitions.csv.gz"
```

`--reference` est facultatif pour une reconstruction locale indépendante, mais obligatoire pour
la première publication. Si fourni, son SHA-256 historique et l'égalité stricte des lignes,
de leur ordre et des cinq colonnes sont contrôlés. Les empreintes des trois partitions PhiUSIIL
historiques sont toujours contrôlées. Aucun remplacement silencieux si les versions, effectifs
ou empreintes diffèrent. Le CSV canonique utilise LF, UTF-8 et des champs entre guillemets ;
le gzip sans nom de fichier et sans date a une empreinte potentiellement différente du gzip
historique. Le manifeste enregistre les deux références et le SHA-256 du CSV non compressé.
La stabilité binaire du gzip entre versions de zlib n'est pas garantie : le hash du CSV est la
référence de contenu canonique. Ne pas supprimer l'original EDA.

## Contrôles

- 377 088 lignes : 156 415 phishing (0), 220 673 légitimes (1).
- Train 225 613 ; validation 77 750 ; test 73 725.
- PhiUSIIL 235 287 ; ISCX 35 378 ; OWS 75 978 ; LegitPhish 30 445.
- Aucun doublon exact d'URL, aucun groupe partagé entre partitions, cinq colonnes non nulles.
- Le script compare également les données après sérialisation/désérialisation.

## Publier après validation des licences

Confirmer le MD5 OWS et l'origine du fichier ISCX (voir `dataset_licenses.md`).
Renseigner les résultats et obtenir l'accord du reviewer. Vérifier que le service S3 est actif
et que la configuration pointe vers le bucket d'équipe. Ne pas partager les identifiants.
Depuis le worktree, utiliser le fichier d'environnement local du dépôt principal :

```powershell
$env:PHISHING_ENV_FILE = Join-Path $repo '.env'
uv run --locked python -m phishing_detection.data.rebuild_v1 --data-dir "$repo/data" --out "$repo/data/ticket53_v1" --reference "$repo/data/ticket53_bias/partitions.csv.gz" --publish --confirm-redistribution
```

La publication explicite réutilise `upload_csv_payload` (validation, SHA-256, lecture après écriture,
restauration du couple précédent si possible). Les deux objets supplémentaires `manifest.json`
et `LICENSES.md` sont aussi relus. Ce n'est pas une transaction S3 atomique ; en cas d'échec,
ne pas considérer la publication terminée. Les clés sont sous `processed/v1/`, pas `raw/`.

## Charger depuis S3 (v0 reste le défaut)

```python
from phishing_detection.data import load_data_config
from phishing_detection.data.loader import get_dataset_hash, load_dataset

config = load_data_config(dataset_version="v1")
dataset = load_dataset(config=config)
print(len(dataset), dataset.groupby("split").size())
print(get_dataset_hash(config=config))
```

Le pipeline minimal accepte `--dataset-version v1`, charge le profil v1 et conserve le split.
Il entraîne sur train, calcule ses métriques sur validation et ne calcule pas les features du test.
Ce pipeline minimal n'est pas le modèle définitif du TICKET-56. Après intégration TICKET-54,
le pipeline utilise automatiquement les 13 features via `FEATURE_NAMES`.
Les métriques finales du test restent à traiter dans le ticket d'évaluation.

## CI et tests

Le notebook 03 déjà nettoyé sur TICKET-54 doit être repris localement sur la branche de correction
TICKET-53 (sans remplacer le notebook par l'ancienne version de l'archive).
Exécuter `uv run --locked ruff format notebooks/03_eda_bias_correction.ipynb`,
`uv run --locked ruff check .` et `uv run --locked pytest` sur le vrai dépôt complet.
