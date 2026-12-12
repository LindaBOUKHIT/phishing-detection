# TICKET-79 — Evaluation sur des URL reelles

## Objectif

Evaluer la generalisation du modele HistGradientBoosting v2
sur des URL externes au dataset d'entrainement.

## Dataset externe

- 3804 URL uniques.
- 1902 phishing : PhishTank, du 1 au 12 decembre 2026.
- 1902 URL presumees legitimes : Common Crawl CC-MAIN-2026-47.
- 1189 domaines phishing et 40 domaines legitimes.
- Aucun chevauchement exact avec le dataset interne.
- Aucune donnee sensible detectee apres filtrage.
- Aucune URL cible visitee.
- Aucun reentrainement sur les donnees externes.

## Modele

- HistGradientBoostingClassifier.
- 12 features lexicales, version v2.
- Feature is_https exclue.
- Seuil de classification : 0.5.
- Reproduction locale de la configuration officielle.
- Identite avec le champion distant non verifiee.

## Resultats

| Metrique | Validation interne | Externe |
|---|---:|---:|
| Accuracy | 86.99 % | 61.20 % |
| F1 phishing | 82.47 % | 69.95 % |
| Precision | 88.63 % | 57.08 % |
| Rappel | 77.11 % | 90.33 % |

### Matrice de confusion

- TP : 1718
- TN : 610
- FP : 1292
- FN : 184
- FPR : 67.93 %
- ROC-AUC : 64.40 %

## Conclusion

Le modele conserve un rappel eleve sur les phishing recents,
mais produit trop de faux positifs sur les URL legitimes.

Les performances internes ne suffisent donc pas a garantir
la generalisation sur des donnees externes.

## Limites

- Les labels legitimes sont presumes, non verifies individuellement.
- Les sources et periodes different entre les deux classes.
- Le dataset est artificiellement equilibre.
- Les URL legitimes proviennent de seulement 40 domaines.
- Le filtrage des donnees sensibles est heuristique.
- Les dix erreurs selectionnees sont des erreurs a forte confiance.
- Leurs explications sont des hypotheses, non des preuves causales.
- Les URL brutes et les fichiers binaires ne sont pas publies.
- Les archives et flux publics peuvent evoluer.
- Une nouvelle collecte ne garantit pas les memes donnees.

## MLflow

Experience : ticket79-real-urls

Run de reference :
91574425fc56464895886865f4528b3e

Run evaluation externe :
acb16774c2024ff8acd82e8326e8a20a

Ces runs appartiennent a une instance MLflow locale.

## Validation technique

- Ruff : OK.
- uv lock --check : OK.
- Pytest : 450 passed, 3 skipped, 61 warnings.
- Parite des predictions Joblib / MLflow : OK.

## Livrable principal

notebooks/03_urls_reelles.ipynb

Relecteur : Bachar.

## Procedure de reproduction

Depuis la racine du depot :

1. Installer les dependances avec uv sync --locked.
2. Configurer PHISHING_DATASET_PATH vers le dataset v1.1.
3. Demarrer l'instance MLflow locale sur le port 5000.
4. Placer le fichier PhishTank dans data/ticket79/raw/.
5. Executer les scripts dans cet ordre :

   - scripts/ticket79/train_reference.py
   - scripts/ticket79/prepare_phishing.py
   - scripts/ticket79/collect_legitimate.py
   - scripts/ticket79/prepare_external_dataset.py
   - scripts/ticket79/evaluate_external.py

6. Executer notebooks/03_urls_reelles.ipynb.

La reproduction exacte necessite les fichiers sources historiques
identifies par leurs SHA256 dans les metadonnees.
Une nouvelle collecte peut produire des resultats differents.

Les scripts conservent les controles d'integrite de l'experience
originale. Les donnees brutes ne sont pas distribuees avec le depot.
