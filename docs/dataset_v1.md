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
uv run --locked python -m phishing_detection.data.rebuild_v1 --data-dir "$repo/data" --out "$repo/data/ticket53_v11_rebuilt" --reference "$repo/data/ticket53_bias/partitions.csv.gz"
```

`--reference` est facultatif pour une reconstruction locale indépendante, mais obligatoire pour
la première publication. Si fourni, son SHA-256 historique et l'égalité stricte des lignes avant filtrage,
de leur ordre et des cinq colonnes sont contrôlés. Les empreintes des trois partitions PhiUSIIL
historiques sont toujours contrôlées. Aucun remplacement silencieux si les versions, effectifs
ou empreintes diffèrent. Le CSV canonique filtré utilise LF, UTF-8 et csv.writer (QUOTE_MINIMAL) ;
le gzip sans nom de fichier et sans date a une empreinte potentiellement différente du gzip
historique. Le manifeste enregistre les deux références et le SHA-256 du CSV non compressé.
La stabilité binaire du gzip entre versions de zlib n'est pas garantie : le hash du CSV est la
référence de contenu canonique. Ne pas supprimer l'original EDA.

## Contrôles historiques avant filtrage

- 377 088 lignes : 156 415 phishing (0), 220 673 légitimes (1).
- Train 225 613 ; validation 77 750 ; test 73 725.
- PhiUSIIL 235 287 ; ISCX 35 378 ; OWS 75 978 ; LegitPhish 30 445.
- Aucun doublon exact d'URL, aucun groupe partagé entre partitions, cinq colonnes non nulles.
- Le script compare également les données après sérialisation/désérialisation.

## Publier après validation des licences

Le MD5 OWS a été confirmé localement ; confirmer encore l’origine du fichier ISCX et les droits (voir `dataset_licenses.md`).
Renseigner les résultats et obtenir l'accord du reviewer. Vérifier que le service S3 est actif
et que la configuration pointe vers le bucket d'équipe. Ne pas partager les identifiants.
Depuis le worktree, utiliser le fichier d'environnement local du dépôt principal :

```powershell
$env:PHISHING_ENV_FILE = Join-Path $repo '.env'
uv run --locked python -m phishing_detection.data.rebuild_v1 --data-dir "$repo/data" --out "$repo/data/ticket53_v11_publish" --reference "$repo/data/ticket53_bias/partitions.csv.gz" --publish --confirm-redistribution
```

La publication explicite réutilise `upload_csv_payload` (validation, SHA-256, lecture après écriture,
restauration du couple précédent si possible). Les deux objets supplémentaires `manifest.json`
et `LICENSES.md` sont aussi relus. Ce n'est pas une transaction S3 atomique ; en cas d'échec,
ne pas considérer la publication terminée. Les clés sont sous `processed/v1.1/`, pas `raw/`.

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
le pipeline utilise automatiquement les features de `FEATURE_NAMES` (12 depuis la v2, sans `is_https`, TICKET-93).
Les métriques finales du test restent à traiter dans le ticket d'évaluation.

## CI et tests

Le notebook 03 déjà nettoyé sur TICKET-54 doit être repris localement sur la branche de correction
TICKET-53 (sans remplacer le notebook par l'ancienne version de l'archive).
Exécuter `uv run --locked ruff format notebooks/03_eda_bias_correction.ipynb`,
`uv run --locked ruff check .` et `uv run --locked pytest` sur le vrai dépôt complet.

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
