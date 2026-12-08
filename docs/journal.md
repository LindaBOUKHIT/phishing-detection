# Journal de l'équipe

Comptes rendus des reviews de sprint. Le plus récent en haut.

## Review du sprint 1 : 07/12/2026

- **Lieu** : Discord
- **Présents** : Linda Boukhit, Nassim Mezzai, Ibrahima Baldé, Ababacar Ndiaye, Bachar Ben Slama
- **Animation et rédaction** : Linda Boukhit, Scrum Master
- **Version Word** : [PV-review-sprint1.docx](PV-review-sprint1.docx)

### 1. Bilan du sprint 1

Le sprint 1 s'est déroulé du 3 au 6 décembre 2026. Son objectif était qu'une URL saisie dans
l'interface React reçoive une prédiction du modèle @champion, enregistrée dans PostgreSQL, le tout
lancé avec la commande `docker compose up`.

Cet objectif n'est pas atteint. Il manque encore le modèle entraîné, l'API et l'enregistrement des
prédictions dans la base. Sur les 19 tickets du sprint, 10 sont terminés, c'est-à-dire fusionnés
dans la branche `dev`. La plupart des autres sont déjà en relecture.

- **Linda** a préparé le dépôt, les règles de contribution et le fichier `config.yaml`. Le docker
  compose, qui lance PostgreSQL, RustFS et MLflow, est fusionné. Le Dockerfile de l'API et
  l'intégration continue sont en relecture.
- **Nassim** a terminé ses trois tickets : l'envoi du dataset sur le stockage S3, l'analyse
  exploratoire et une première version des features.
- **Ibrahima** a livré la maquette, le projet React, un premier calcul de dérive avec Grafana et le
  script de démo. La suite du front est déjà prête en relecture.
- **Ababacar** a ouvert la PR de l'API FastAPI (tickets 45 et 46), sur laquelle des corrections ont
  été demandées. La table des prédictions (ticket 47) n'est pas commencée.
- **Bachar** a ouvert la PR de l'entraînement du modèle (ticket 43). L'enregistrement du modèle dans
  MLflow (ticket 44) reste à faire.

### 2. Démonstration

Linda a montré le lancement de PostgreSQL, RustFS et MLflow avec une seule commande. Nassim a montré
le dataset rangé dans le stockage S3. Ibrahima a présenté l'interface React et le tableau de bord
Grafana.

### 3. Décisions

1. Tout le monde utilise le même fichier `features.py`, celui de Nassim.
2. L'API répond au format défini dans le contrat C5.
3. Chacun ouvre sa PR tôt, même en brouillon, pour que les autres voient l'avancement.
4. RustFS remplace MinIO, qui ne publie plus d'image Docker.
5. Les cinq nouvelles clés de monitoring sont ajoutées dans `config.yaml`.
6. Les tickets non terminés sont reportés dans le sprint 2.

### 4. Organisation du sprint 2

Le sprint 2 se déroule du 7 au 10 décembre. La priorité est de finir et de fusionner les PR déjà
ouvertes, en particulier celles du modèle et de l'API, qui bloquent le reste du projet.

Dans le planning de départ, Bachar et Ababacar avaient chacun sept tickets, alors que d'autres
membres de l'équipe avaient déjà presque fini. Cinq tickets ont donc été réattribués : le
preprocessing (57) passe à Nassim, les tests du pipeline (61) et les tests de l'API (64) passent à
Ibrahima, la reproductibilité (60) et la CI avec le build Docker (67) passent à Linda.

- **Bachar** (le modèle) : fin des tickets 43 et 44, entraînement final (58), promotion du modèle
  @champion (59).
- **Ababacar** (l'API) : fin des tickets 45 et 46, table des prédictions (47), test de parité (62),
  gestion des erreurs (63).
- **Nassim** (les données) : choix des features (53), `features.py` v1 (54), validation des données
  (55), comparaison de modèles (56), preprocessing (57).
- **Ibrahima** (le front et les tests) : fin du front, dont le code est déjà en relecture, et tests
  (61 et 64).
- **Linda** (l'outillage) : CI (39 et 67), docker compose de bout en bout (51), reproductibilité
  (60), premier lancement automatique (68), README (70).

### Prochaine réunion

Review du sprint 2, le jeudi 10 décembre 2026 au soir.
