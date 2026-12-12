# TICKET-85 — Questions probables du jury

Fiche commune aux cinq membres. Répondre en 20 à 40 secondes, avec un exemple ou une preuve quand c'est pertinent. Les chiffres ci-dessous correspondent aux expériences déjà réalisées ; ne pas les présenter comme des garanties de production.

## A. Problématique et données

### 1. Quel est l'objectif du projet ?
Détecter le phishing à partir des URL et construire une chaîne MLOps qui permet de reproduire, entraîner, servir, surveiller et améliorer le modèle.

### 2. Pourquoi exclure les colonnes HTML ?
Nous souhaitons prédire à partir du texte de l'URL, sans visiter le site. Récupérer le HTML ajouterait des coûts, des délais et des risques de sécurité. En contrepartie, nous perdons les signaux liés au contenu des pages.

### 3. Pourquoi ne pas utiliser uniquement PhiUSIIL ?
L'analyse exploratoire a révélé des biais, notamment des URL légitimes presque exclusivement HTTPS et sans chemin. Des sources supplémentaires diversifient les structures ; elles ne suppriment pas nécessairement tous les biais.

### 4. Quelles sources avez-vous utilisées ?
PhiUSIIL, LegitPhish, OWS et ISCX pour les données internes. PhishTank et Common Crawl uniquement pour l'évaluation externe du TICKET-79.

### 5. Combien d'URL avez-vous ?
235 795 lignes dans PhiUSIIL initial, 377 088 URL dans le dataset multisource avant filtrage de confidentialité, 373 817 après filtrage. L'évaluation externe contient 3 804 URL.

### 6. Comment protégez-vous les données personnelles ?
Des règles détectent des motifs potentiellement sensibles, notamment e-mails, tokens et identifiants. 3 271 URL ont été retirées du dataset interne. Le filtrage est heuristique, pas une garantie d'anonymisation. Les données brutes ne doivent pas apparaître dans les livrables ou la démo.

### 7. Comment savez-vous que les URL externes sont légitimes ?
Les URL légitimes sont présumées telles parce qu'elles proviennent de 40 domaines de confiance et de captures Common Crawl. Leur contenu individuel n'a pas été vérifié. Les phishing proviennent de signalements PhishTank vérifiés et encore en ligne lors de la collecte.

## B. Fuite de données et features

### 8. Qu'est-ce que le data leakage ?
C'est l'utilisation, durant l'entraînement ou la sélection du modèle, d'informations qui ne devraient pas être disponibles, notamment celles du test ou de la cible. Cela peut gonfler artificiellement les scores.

### 9. Comment avez-vous limité les fuites ?
Déduplication, séparation par groupes, contrôle des chevauchements, scaler ajusté sur le train uniquement. Ces contrôles ne prouvent pas l'absence de toute similarité entre campagnes.

### 10. Quels sont les splits ?
Train : 223 563 URL ; validation : 77 117 ; test réservé : 73 137. Le train sert à ajuster le modèle, la validation à la sélection, le test réservé à une évaluation indépendante. Le TICKET-79 n'a pas utilisé le test réservé pour entraîner ou choisir le modèle.

### 11. Pourquoi supprimer is_https ?
HTTPS chiffre la connexion mais ne garantit pas la légitimité. 81,02 % des URL de phishing récentes de notre échantillon utilisent HTTPS. La suppression réduit la dépendance directe à ce signal, sans prouver une meilleure généralisation ni éliminer tout signal indirect du protocole.

### 12. Quelles sont les 12 features v2 ?

| Feature | Définition |
| --- | --- |
| url_length | Longueur de l'URL brute |
| num_dots | Nombre de points |
| num_subdomains | Nombre de sous-domaines selon la règle d'extraction |
| tld_length | Longueur du dernier label DNS |
| tld_is_com | Indicateur d'extension .com |
| tld_is_two_letters | Indicateur d'extension à deux lettres |
| query_length | Longueur de la chaîne de paramètres |
| num_hyphens | Nombre de tirets |
| num_digits | Nombre de chiffres |
| special_char_ratio | Proportion de caractères non alphanumériques |
| url_entropy | Entropie de Shannon des caractères |
| num_suspicious_words | Nombre de mots suspects distincts détectés |

### 13. Qu'est-ce que l'entropie ?
Une mesure de la diversité et de la distribution des caractères. Une entropie élevée n'est pas à elle seule une preuve de phishing.

### 14. Comment avez-vous choisi les features ?
Analyse exploratoire de 29 variables candidates, comparaison et ablations. 13 variables retenues en v1, puis suppression de is_https en v2. La sélection a été effectuée sur les données internes, sans l'échantillon externe du TICKET-79.

### 15. Pourquoi une fonction compute_features commune ?
Pour limiter le training-serving skew : le calcul et l'ordre des variables doivent être identiques à l'entraînement et en inférence.

## C. Modèle et pipeline

### 16. Quels modèles avez-vous comparés ?
Quatre familles, huit configurations : régression logistique, Gradient Boosting, Random Forest, HistGradientBoosting. Comparaison initiale avec les features v1.

| Modèle / configuration | F1 phishing validation v1 |
| --- | ---: |
| Logistic Regression (baseline) | 68,88 % |
| Gradient Boosting (meilleure configuration) | 84,37 % |
| Random Forest (meilleure configuration) | 84,82 % |
| HistGradientBoosting (hgb_1) | 85,88 % |

### 17. Pourquoi HGB ?
Meilleur F1 phishing dans cette comparaison v1 et compromis intéressant en temps d'entraînement et taille du modèle. La comparaison ne démontre pas qu'il est optimal sur tout futur trafic.

### 18. Comment fonctionne HGB ?
Il ajoute des arbres successifs qui optimisent progressivement une fonction de perte, en s'appuyant sur des histogrammes des variables pour accélérer la construction des arbres.

### 19. Pourquoi pas le deep learning ?
Les entrées sont 12 variables tabulaires. Les modèles classiques sont une première approche adaptée, relativement légère et simple à servir. Le deep learning pourrait être étudié dans un futur travail avec des représentations différentes.

### 20. Pourquoi StandardScaler ?
Utile notamment à la régression logistique ; un pipeline commun facilite les comparaisons. Les arbres n'en ont généralement pas besoin. Le scaler est ajusté uniquement sur le train.

### 21. Pourquoi le seuil 0,5 ?
C'est le seuil de référence configuré pour l'évaluation externe. Le modifier change le compromis entre faux positifs et faux négatifs. Toute calibration doit être faite sur des données distinctes du test externe.

### 22. Pourquoi le F1 et pas seulement l'accuracy ?
Le F1 combine précision et rappel. L'accuracy peut masquer des erreurs sur une classe minoritaire. Nous utilisons aussi les taux de faux positifs, le rappel et le ROC-AUC.

## D. Architecture et données

### 23. Quelle différence entre ML et MLOps ?
Le ML construit le modèle ; le MLOps organise son cycle de vie, les données, les expériences, le déploiement, la surveillance et les mises à jour.

### 24. Pourquoi Docker ?
Isolation des services et des dépendances, environnement plus reproductible, déploiement facilité.

### 25. Pourquoi Docker Compose ?
Il orchestre le démarrage de plusieurs services et leur configuration réseau dans un environnement commun.

### 26. Pourquoi RustFS / S3 ?
Le stockage objet compatible S3 centralise les datasets et les artefacts. Les clés versionnées et les hashes facilitent la traçabilité ; la présence de S3 ne rend pas les objets automatiquement immuables.

### 27. À quoi sert config.yaml ?
Centraliser les paramètres de données, modèle, seuils et autres réglages pour éviter de modifier le code à chaque expérience.

### 28. Pourquoi SHA-256 ?
Identifier une copie exacte d'un fichier et détecter une modification. Un hash calculé localement ne garantit pas à lui seul l'authenticité de la source.

## E. MLflow

### 29. Pourquoi MLflow ?
Traçabilité des expériences, paramètres, métriques, artefacts et versions de modèles. Il facilite les comparaisons et le retour à une version identifiée.

### 30. Tracking ou Model Registry ?
Tracking conserve les expériences ; le Registry gère les versions des modèles et leurs alias de cycle de vie.

### 31. Champion ou challenger ?
Le champion est la version de référence destinée au service ; le challenger est un candidat évalué avant promotion. L'alias ne garantit pas à lui seul que chaque instance API a effectivement rechargé le modèle.

### 32. Quels seuils minimaux ?
Accuracy 80 % et F1 75 % dans la configuration connue. Ce sont des critères internes, pas une garantie de robustesse externe. La règle exacte de promotion doit être montrée depuis le code actuel.

### 33. Si le challenger est moins performant ?
Le principe est de conserver le champion et tracer la décision. Confirmer les conditions exactes de comparaison et de promotion sur la version intégrée.

### 34. Peut-on revenir à un ancien modèle ?
Le registre permet de réattribuer un alias à une version antérieure, si elle reste compatible avec les features et le pipeline de service. Vérifier la procédure de rollback avant de l'affirmer comme testée.

## F. API et interface

### 35. Pourquoi FastAPI ?
API Python avec validation des entrées, documentation automatique et intégration du pipeline ML.

### 36. Que se passe-t-il quand un utilisateur saisit une URL ?
Interface, validation par l'API, extraction des 12 features, application du pipeline, retour de la classe et du score. Vérifier les noms exacts des champs dans le contrat API courant.

### 37. Le système visite-t-il les sites ?
Non pour l'extraction lexicale : la chaîne de caractères est analysée sans télécharger les pages cibles.

### 38. Si une URL est invalide ?
L'API doit retourner une erreur explicite pour une entrée rejetée, sans crash. Tester un exemple conforme aux règles de validation actuelles avant la soutenance.

### 39. Pourquoi ne pas charger le modèle à chaque requête ?
Cela augmenterait les coûts et la latence. Un modèle en mémoire peut être réutilisé puis rafraîchi lors d'un changement de version.

### 40. Comment garantir la compatibilité modèle / API ?
Contrôler le nombre, le nom et l'ordre des features, la version de leur contrat, puis tester la parité des prédictions.

## G. Monitoring et réentraînement

### 41. Pourquoi surveiller après déploiement ?
Les URL et les techniques de phishing changent. La performance peut diminuer après l'entraînement.

### 42. Qu'est-ce que le data drift ?
Une évolution de la distribution des entrées par rapport à une référence, par exemple la longueur des URL.

### 43. Data drift ou concept drift ?
Le data drift concerne les entrées ; le concept drift concerne le changement de relation entre les entrées et les labels.

### 44. Pourquoi Evidently ?
Pour comparer les distributions, détecter des dérives statistiques et générer des rapports.

### 45. Si un drift est détecté ?
Une alerte et éventuellement un réentraînement selon les conditions configurées. Le candidat doit être évalué avant promotion ; un drift n'est pas une preuve de baisse des performances.

### 46. Peut-on mesurer l'accuracy en production sans vrais labels ?
Non. On peut surveiller les distributions et les prédictions, mais pas mesurer directement accuracy et F1 sans vérité terrain.

### 47. Pourquoi un cooldown de 24 heures ?
Limiter les réentraînements trop fréquents et les coûts. C'est le réglage de la configuration connue, à confirmer sur la version de la démo.

## H. Évaluation externe : questions difficiles

| Métrique | Validation HGB v2 | Externe HGB v2 |
| --- | ---: | ---: |
| Accuracy | 86,99 % | 61,20 % |
| F1 phishing | 82,47 % | 69,95 % |
| Précision phishing | 88,63 % | 57,08 % |
| Rappel phishing | 77,11 % | 90,33 % |
| ROC-AUC | Non reporté ici | 64,40 % |
| Taux de faux positifs | Non reporté ici | 67,93 % |

### 48. Pourquoi la baisse d'accuracy externe ?
Décalage des distributions et nombreux faux positifs. Les deux classes externes proviennent de sources et de périodes différentes ; cette sélection peut aussi introduire un biais.

### 49. Votre modèle est-il mauvais ?
La validation interne est encourageante, mais l'évaluation externe montre qu'il n'est pas suffisamment robuste comme protection autonome.

### 50. Pourquoi présenter des résultats faibles ?
Parce que l'objectif est de mesurer la généralisation honnêtement. Le résultat identifie une limite importante et oriente les améliorations futures.

### 51. Combien de phishing sont détectés ?
1 718 sur 1 902 (90,33 %). 184 faux négatifs, 1 292 faux positifs et 610 vrais négatifs.

### 52. Pourquoi autant de faux positifs ?
Les URL légitimes avec paramètres ont un FPR de 88,12 % dans l'échantillon. Certaines structures lexicales peuvent se ressembler entre classes. Les dix analyses d'erreurs proposent des hypothèses, pas des preuves causales.

### 53. Comment vérifier l'indépendance ?
Aucun chevauchement exact avec les 373 817 URL internes. 2 958 URL externes (77,76 %) ont des groupes de domaines inconnus du train. Des similarités non détectées peuvent subsister.

### 54. Pourquoi ne pas réentraîner immédiatement sur ces URL ?
Pour préserver l'indépendance du jeu d'évaluation. Leur réutilisation future pour entraîner ou calibrer nécessiterait un nouveau test indépendant.

### 55. Pourquoi ne pas augmenter le seuil ?
Cela peut réduire les faux positifs mais augmenter les faux négatifs. Il faut calibrer sur un autre jeu et vérifier le résultat sur un test indépendant. Le ROC-AUC externe de 64,40 % indique aussi une capacité de classement limitée.

### 56. Avez-vous évalué exactement le champion déployé ?
Non : une reproduction locale du HGB v2 selon la configuration officielle a été évaluée. La parité Joblib/MLflow locale est vérifiée ; l'identité avec le champion distant ne l'est pas.

### 57. Pourquoi 50 % de phishing ?
L'échantillon est équilibré pour faciliter la comparaison des classes. Il ne reflète pas nécessairement la prévalence en production ; la précision dépend de cette prévalence.

### 58. Comment améliorer le modèle ?
Diversifier les sources légitimes, enrichir les signaux, contrôler les biais de collecte, calibrer les seuils séparément et réaliser une nouvelle validation temporelle indépendante.

## I. Organisation, qualité et reproductibilité

### 59. Pourquoi Scrum ?
Découper le projet, suivre les dépendances, répartir les tâches et faciliter l'intégration progressive.

### 60. Pourquoi Jira ?
Gérer les tickets, responsables, états et dépendances ; le board sert de preuve de suivi collectif.

### 61. Pourquoi les Pull Requests ?
Permettre les revues de code et les contrôles avant intégration dans la branche commune.

### 62. À quoi sert la CI/CD ?
Automatiser les vérifications, tests, builds et éventuellement le déploiement selon les workflows réellement configurés.

### 63. Combien de tests ?
Lors de la validation du TICKET-79 : 450 réussis, zéro échec, trois tests optionnels ignorés et 61 avertissements. Vérifier les chiffres de la branche finale avant l'oral.

### 64. Pourquoi Ruff ?
Détecter certaines erreurs et incohérences de style, et normaliser le format du code Python.

### 65. Pourquoi uv.lock ?
Verrouiller les dépendances pour faciliter la reproduction de l'environnement.

### 66. Comment vous êtes-vous organisés à cinq ?
Répartition par blocs, contrats communs, tickets, revues et intégration. Chaque membre doit pouvoir expliquer le parcours d'une URL et le cycle de vie du modèle.

## Fiche chiffres à retenir

| Indicateur | Valeur |
| --- | ---: |
| PhiUSIIL initial | 235 795 |
| Dataset interne final | 373 817 |
| URL exclues au filtrage de confidentialité | 3 271 |
| Features candidates / v1 / v2 | 29 / 13 / 12 |
| Familles / configurations | 4 / 8 |
| F1 HGB v1 validation | 85,88 % |
| Accuracy / F1 HGB v2 validation | 86,99 % / 82,47 % |
| URL externes | 3 804 (1 902 par classe) |
| Accuracy / F1 externe | 61,20 % / 69,95 % |
| Rappel / FPR externe | 90,33 % / 67,93 % |
| Tests réussis au TICKET-79 | 450 |
