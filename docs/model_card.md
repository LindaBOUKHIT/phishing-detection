# Carte du modèle : détecteur d'URLs de phishing

Fiche d'identité du modèle servi par l'API (alias MLflow `@champion` du modèle
`phishing-url-classifier`). TICKET-80.

> Les cases **À compléter** attendent le modèle final (TICKET-94) et le test sur des URLs
> réelles (TICKET-79).

## 1. À quoi il sert

- **Entrée** : une URL, en texte. Le modèle ne visite jamais le site (pas de requête HTTP,
  pas de DNS, pas de WHOIS).
- **Sortie** : `phishing` ou `legitimate`, une probabilité de phishing, et jusqu'à 3 explications
  en français (contrat C5).
- **Seuil** : on répond `phishing` si la probabilité est d'au moins 0,5 (`inference.phishing_threshold`).
- **Usage prévu** : une aide pour un utilisateur qui hésite devant un lien. Ce n'est pas un filtre
  de sécurité qui bloque automatiquement.

## 2. Données

**Dataset v1.1** (`processed/v1.1/partitions.csv.gz`, release GitHub `dataset-v1.1.0`) :
373 817 URLs issues de 4 sources. PhiUSIIL, OWS et LegitPhish sont sous licence CC BY 4.0 ;
ISCX-URL2016 (UNB) est redistribuable à condition de citer le dataset et son article. Détail et
citations dans [dataset_licenses.md](dataset_licenses.md).

| Source | URLs | Rôle |
|---|---:|---|
| PhiUSIIL (UCI #967) | 232 337 | dataset du sujet |
| OWS | 75 977 | sites légitimes et malveillants variés |
| ISCX | 35 182 | sites légitimes |
| LegitPhish v2 | 30 321 | phishing et légitimes récents (2025) |

- **Classes** : 153 342 phishing (label 0), 220 475 légitimes (label 1).
- **Découpage par domaine** : train 223 563, validation 77 117, test 73 137. Toutes les URLs d'un
  même domaine sont dans la même partie, pour que le modèle ne « reconnaisse » pas un site déjà vu.
- **Test réservé** : il ne sert ni à choisir le modèle ni à régler ses paramètres.
- **Données personnelles** : 3 271 URLs contenant un e-mail, un mot de passe, un jeton, etc. ont été
  retirées du dataset (11 règles, `data/privacy.py`). Les URLs reçues par l'API sont masquées
  avant d'être enregistrées (TICKET-92) : `?email=jean@mail.com` devient `?email=***`.

**Pourquoi 4 sources ?** Avec PhiUSIIL seul, le modèle apprenait des détails propres à ce dataset
au lieu de reconnaître le phishing (voir §5). Mélanger les sources réduit ce biais.

## 3. Features (contrat C2, version v2)

12 features calculées uniquement à partir du texte de l'URL (`features.py`) :
`url_length`, `num_dots`, `num_subdomains`, `tld_length`, `tld_is_com`, `tld_is_two_letters`,
`query_length`, `num_hyphens`, `num_digits`, `special_char_ratio`, `url_entropy`,
`num_suspicious_words`.

**Colonnes exclues, et pourquoi :**

| Colonnes | Raison |
|---|---|
| Contenu de la page (`HasTitle`, `NoOfImage`, `HasPasswordField`…) | l'API ne reçoit que l'URL, pas la page |
| `URLSimilarityIndex`, `TLDLegitimateProb`, `URLCharProb` | calculées sur tout le dataset, test compris : fuite de données |
| `Domain`, `TLD` bruts | le modèle apprendrait des noms de sites par cœur |
| `is_https` (retirée en v2, TICKET-93) | biais des sources, voir §5 |

## 4. Modèle et métriques

**Modèle retenu** : `HistGradientBoostingClassifier` (scikit-learn), choisi parmi 4 familles et
8 configurations (TICKET-56, [docs/ticket56](ticket56/)). Paramètres : `max_iter=100`,
`learning_rate=0.1`, `max_leaf_nodes=31`, `random_state=42`.

**Seuils pour devenir `@champion`** (`config.yaml`) : accuracy ≥ 0,80 et F1 phishing ≥ 0,75.

| Mesure (validation) | Baseline (régression logistique) | Modèle retenu, 13 features (TICKET-56) | Modèle retenu, 12 features v2 |
|---|---:|---:|---:|
| Accuracy | 0,767 | 0,892 | ≈ 0,87 (essai du 08/12) |
| F1 phishing | 0,689 | 0,859 | ≈ 0,82 (essai du 08/12) |
| ROC-AUC | 0,836 | 0,971 | **À compléter** |
| Taux de faux positifs | 15,6 % | 6,7 % | **À compléter** |
| Phishing non détectés | 35,0 % | 17,1 % | **À compléter** |

| Mesure finale | Valeur |
|---|---:|
| Accuracy sur le **test** (modèle v2 final) | **À compléter (TICKET-94)** |
| F1 phishing sur le **test** | **À compléter (TICKET-94)** |
| Résultat sur des URLs réelles et récentes | **À compléter (TICKET-79)** |

Le passage de 13 à 12 features coûte environ 2 points, mais le modèle ne s'appuie plus sur un
signal trompeur (§5).

## 5. Biais connus

1. **HTTPS (corrigé en v2).** Dans nos sources, les sites légitimes sont presque tous en https
   (LegitPhish 99 %, PhiUSIIL 100 %), et les phishing surtout en http (LegitPhish : 5 % en https).
   Le modèle avait appris « https = site sûr », alors qu'aujourd'hui la plupart des sites de
   phishing sont en https. `is_https` était sa 2e feature la plus utilisée : on l'a retirée.
2. **PhiUSIIL seul.** Le premier modèle, entraîné sur PhiUSIIL uniquement, donnait
   une page Wikipédia à 100 % phishing. Les URLs légitimes de PhiUSIIL sont surtout des adresses
   de sites courtes : une URL longue ou avec un chemin ressemblait donc
   à du phishing. Le dataset v1.1 à 4 sources réduit ce biais sans le supprimer.
3. **Période et provenance.** Les sources ont été collectées à des dates différentes, certaines il y a
   plusieurs années. Les techniques de phishing changent vite : le modèle peut rater des formes récentes. C'est pour ça qu'on surveille la dérive (§7).
4. **Langue.** Les mots suspects (`login`, `verify`, `bank`…) sont en anglais. Une URL de phishing
   en français (`connexion`, `banque`) n'est pas repérée par cette feature.

## 6. Limites : ce que le modèle ne sait pas faire

- **Il ne voit pas la page.** Un site de phishing hébergé sur une URL propre et courte
  (`https://secure-pay.com`) peut passer. Un site légitime avec une URL longue et pleine de
  paramètres peut être signalé.
- **Il ne connaît pas la réputation des domaines.** Il ne sait pas que `paypal.com` est le vrai
  site et `paypa1.com` une imitation, sauf par des indices dans le texte.
- **Il ne suit pas les redirections ni les liens raccourcis** (`bit.ly/...`).
- **Ce n'est pas une garantie.** Environ 1 URL sur 10 est mal classée en validation. La réponse
  « légitime » ne veut pas dire « sûre ».

## 7. Suivi en production

- **Dérive** : Evidently compare les features des 1 000 dernières prédictions avec 5 000 URLs du
  dataset. Si plus de 30 % des features dérivent, l'alerte Grafana se déclenche.
- **Retours utilisateurs** : chaque prédiction peut être notée correcte ou non (`/feedback`).
- **Compatibilité** : l'API refuse un modèle entraîné sur une autre version des features
  (tag MLflow `feature_version`, TICKET-54).
- **Nouveau modèle** : il ne devient `@champion` que s'il passe les seuils (accuracy ≥ 0,80,
  F1 ≥ 0,75) **et** a un F1 phishing strictement supérieur à celui du champion actuel. À égalité,
  le champion reste en place et le nouveau modèle reçoit l'alias `@challenger`. S'il n'y a pas
  encore de champion, ou si le champion utilise d'autres features (on ne peut pas comparer), les
  seuils suffisent. Les deux modèles sont évalués sur les mêmes données.
