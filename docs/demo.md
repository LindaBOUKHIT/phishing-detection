# Script de démo (TICKET-84)

> **Version 2 (11/12, corrigée le 12/12 après la revue d'Ababacar).** Mise à jour après les derniers merges : gradient boosting en
> `@champion` (#56), contrôle de compatibilité du modèle (#48), URLs masquées (#54),
> réentraînement sur dérive (#57), champion entraîné sur le dataset v1 au premier lancement
> (#58). Les verdicts sont **à noter la veille** avec le vrai champion (section 2).

**Durée visée :** 8 minutes de démo en direct, dans les 20 minutes de soutenance.
**Fil rouge :** « une URL arrive → le modèle répond et explique → la prédiction est enregistrée
sans donnée perso → on surveille la production → la dérive déclenche un réentraînement ».

---

## 1. Les URLs de la démo

| # | Type | URL | Ce qu'on veut montrer |
|---|------|-----|------------------------|
| 1 | **Légitime** | `https://fr.wikipedia.org/wiki/Hameçonnage` | carte **verte**, faible probabilité |
| 1 bis | Légitime (secours) | `https://www.wikipedia.org` | à utiliser si l'URL 1 sort « phishing » (voir ⚠️) |
| 2 | **Phishing évident** | `http://paypa1-secure-login.com/verify` | carte **rouge**, forte probabilité, 3 raisons |
| 3 | **Piégeuse** | `https://www.paypal.com.secure-account-update.info/login` | le vrai nom de marque est au début, mais le domaine réel est `secure-account-update.info` : HTTPS ne prouve rien (c'est aussi pourquoi `is_https` a été retirée des features en v2) |
| 4 | **Données perso** | `http://secure-bank-login.com/verify?email=jean.dupont@mail.com&token=abc123` | le modèle voit l'URL complète, mais l'historique n'affiche que `?email=***&token=***` (RGPD, #54) |

- Les URLs 2, 3 et 4 sont **inventées** pour la démo : ne pas les ouvrir dans un navigateur.
- Les URLs 1, 2 et 3 sont dans les boutons « Essayer » sous le champ ; les URLs 1 bis et 4 se
  collent à la main.
- ⚠️ **Biais connu, à vérifier la veille.** Dans PhiUSIIL, aucune URL légitime n'a de chemin
  (0 % sur 134 000) : un modèle entraîné sur PhiUSIIL seul classe « phishing » toute URL avec
  un chemin. Test du 11/12 avec un HGB entraîné sur PhiUSIIL seul (v0) : `fr.wikipedia.org/wiki/…`
  → phishing 99,7 %, mais `www.wikipedia.org` → légitime 12,6 %. Le champion de la démo est
  entraîné sur les **4 sources de la v1**, ajoutées justement pour corriger ce biais : vérifier
  qu'il classe bien l'URL 1 en légitime. Sinon, utiliser l'URL 1 bis et **en faire un point de
  la présentation** (limite du modèle → bouton « Le modèle s'est trompé »).

---

## 2. Préparation (la veille et 30 min avant)

### La veille

- [ ] Code gelé : `main` à jour, tag `v1.0` (TICKET-86).
- [ ] **Environnement de démo dédié** : répétition et soutenance se font dans un clone à part,
      jamais dans l'environnement de travail (les `down -v` ci-dessous effacent tout) :
      `git clone https://github.com/LindaBOUKHIT/phishing-detection.git phishing-demo`, puis
      `cd phishing-demo`, `cp .env.example .env` et `git checkout v1.0`. Docker Compose nomme les
      volumes d'après le dossier : ceux de `phishing-demo` sont séparés de ceux du dépôt de travail.
      Arrêter l'environnement de travail avant (`docker compose down`, **sans** `-v`) : mêmes ports.
- [ ] **Répétition générale d'abord** (TICKET-85), dans `phishing-demo`, en déroulant toute la
      section 3, simulation de dérive comprise. Y mesurer deux durées et les noter ici :
      - de la commande de dérive au passage de l'alerte à **Firing** : ____ min ;
      - de **Firing** à l'apparition du run `trigger = drift` dans MLflow (le réentraînement
        tourne dans le service `drift` et retarde aussi le calcul suivant) : ____ min.
      - **Enregistrer la vidéo de secours pendant cette répétition** (section 5) : elle contient
        la simulation de dérive, qu'on ne relance plus après la remise à zéro.
- [ ] **Après la répétition**, remettre à zéro, dans `phishing-demo` uniquement : `docker compose down -v`, puis
      `docker compose up -d`. Indispensable : la répétition a lancé un réentraînement, et la pause
      de 1 h (`monitoring.retrain_cooldown_hours`, #65) empêcherait celui de la soutenance si elle
      a lieu moins d'une heure après. `down -v`
      efface aussi l'historique MLflow (dans PostgreSQL), donc cette pause.
- [ ] Le `down -v` efface aussi les datasets dans S3 : l'init les retélécharge (le serveur de l'UCI
      peut être très lent, compter jusqu'à 20 min ; Internet obligatoire). C'est pour ça qu'on le
      fait **la veille**, pas le jour J.
- [ ] Attendre la fin du service `init` (`docker compose logs -f init`) : il charge les datasets
      et, faute de `@champion`, **entraîne le premier champion sur le dataset v1** (HGB, 12
      features). Ligne attendue : `Version 1 enregistrée, champion : True`.
- [ ] `curl http://localhost:8000/health` → `"status": "ok"`, `model_version`, `feature_version: "v2"`.
- [ ] Tester les URLs de la section 1 avec ce **vrai champion** et **noter verdicts et
      pourcentages** (tableau ci-dessous). Ne pas lancer de simulation de dérive après ce point.
- [ ] Vérifier que le rapport Evidently s'ouvre (`reports/drift_report.html`).
- [ ] Copier la vidéo de secours **hors ligne** sur 2 supports (ordinateur de démo + clé USB).

| URL | Verdict noté la veille | % phishing |
|-----|------------------------|-----------|
| 1 | | |
| 1 bis | | |
| 2 | | |
| 3 | | |
| 4 | | |

> ⚠️ Autre raison du `down -v` : l'init n'entraîne un champion **que s'il n'y en a aucun**. Un ancien
> volume MLflow peut encore contenir un champion à 13 features (avant la v2) : l'API le refuse
> au démarrage (#48) et la pastille affiche « Modèle indisponible ».

### 30 minutes avant

- [ ] `docker compose up -d`, puis `docker compose ps` : tous les services `running`/`healthy`
      (`init` en `exited (0)`).
- [ ] Vider les tables pour un historique propre (même commande sous PowerShell et bash) :
      ```
      echo "TRUNCATE predictions, feedback RESTART IDENTITY; TRUNCATE drift RESTART IDENTITY;" | docker compose exec -T postgres sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'
      ```
      psql exécute les deux ordres l'un après l'autre. La table `drift` n'est créée qu'au premier
      calcul de dérive : juste après un `down -v`, le second ordre affiche
      `relation "drift" does not exist`, sans conséquence (les deux autres tables sont bien vidées).
- [ ] Remplir la base avec un trafic **représentatif de la référence** : en dessous de
      `monitoring.min_current_rows` (30), Evidently ne calcule pas la dérive et Grafana reste vide.
      Envoyer à l'API 500 URLs tirées du dataset qui sert de référence à Evidently (PhiUSIIL),
      **service `drift` arrêté** pendant le remplissage, pour qu'aucun calcul ne tombe sur une
      fenêtre encore incomplète (et ne lance un réentraînement prématuré) :
      ```
      docker compose stop drift
      uv run python -m phishing_detection.monitoring.simulate --from-dataset 500
      docker compose start drift
      ```
      (L'adresse de l'API est lue dans `.env` : `API_URL`, sinon `API_PORT` ; `--api-url` pour la forcer.)
      ⚠️ **Ne pas utiliser `--predictions 30` sans `--drift`** : ces URLs sont trop uniformes
      (6 domaines en `https://www.`) et donnent plus de 90 % de features en dérive face à la
      référence. Cela déclencherait le réentraînement, donc la pause de 1 h, juste avant la soutenance.
      500 URLs, et non 30 ni 200 : avec moins d'URLs, l'échantillon peut encore paraître en
      dérive (41,67 % mesurés à 200 URLs lors d'une revue, 0 % à 500), et les quelques analyses
      faites à la main dans le front (forcément atypiques) restent minoritaires dans la fenêtre
      des 1 000 dernières prédictions.
      Attendre une minute et vérifier dans Grafana que la dérive est calculée et **verte**.
      **À valider dès la répétition** : si elle n'est pas verte, ne pas continuer, faire
      `down -v` et prévenir l'équipe.
- [ ] Ouvrir les onglets dans cet ordre :
  1. le front React : http://localhost:8080
  2. MLflow : http://localhost:5000, page du modèle `phishing-url-classifier`
  3. Grafana : http://localhost:3000, tableau de bord « Phishing Detection : monitoring »
  4. le schéma d'architecture : `docs/images/architecture.png`
- [ ] Vérifier la pastille en haut à droite du front : **« Modèle vN »** en vert.
- [ ] Préparer un terminal à la racine du repo avec la commande de la séquence 5 déjà tapée.
- [ ] Désactiver les notifications, zoom du navigateur à 125 %, mode « ne pas déranger ».

---

## 3. Déroulé minute par minute

| Temps | Écran | Qui parle | Ce qu'on fait / dit |
|-------|-------|-----------|---------------------|
| 0:00 | Schéma d'architecture | | Rappel du parcours d'une URL : S3 → pipeline → MLflow → FastAPI → React → PostgreSQL → Evidently/Grafana. « On va suivre une URL de bout en bout. » |
| 0:45 | Front, onglet Analyser | | **URL 1 (légitime)** : clic sur l'exemple, « Analyser ». Montrer la carte verte, le %, la jauge et le seuil de 50 %. La pastille en haut indique la version du modèle servi. |
| 1:15 | Front | | **URL 2 (phishing)** : carte rouge, % élevé. Lire la section **« Pourquoi ? »** : chaque raison mesure l'effet d'une feature par rapport à une URL typique du train ; ça marche pour n'importe quel modèle, y compris le gradient boosting (#50). |
| 2:00 | Front | | **URL 3 (piégeuse)** : expliquer le piège du sous-domaine. Selon le verdict noté la veille : « le modèle l'a vu » ou « le modèle s'est trompé » → clic sur **« Le modèle s'est trompé »** : le signalement est enregistré dans la table `feedback`, une seule fois par prédiction. |
| 2:45 | Front, onglet Historique | | **URL 4 (données perso)** puis l'onglet Historique : les analyses sont là, et l'URL 4 apparaît avec `email=***&token=***`. « Le modèle a vu l'URL complète ; la base ne garde jamais d'e-mail ni de jeton. » La prédiction signalée affiche « Signalé ». |
| 3:30 | MLflow | | Runs (métriques `accuracy`, `f1`, `precision`, `recall` ; tags `data_hash`, `git_commit`, `dataset_version`, `feature_version`), puis le modèle `phishing-url-classifier` et l'alias **`@champion`** servi par l'API. Règle de promotion : seuils de `config.yaml` + F1 **strictement** supérieur au champion. Le modèle : HistGradientBoosting, retenu par la comparaison des notebooks. |
| 4:30 | Grafana | | Tableau de bord : nombre de prédictions, part de phishing, dérive au dernier calcul (vert). « Evidently compare en continu la production aux données d'entraînement. » |
| 5:15 | Terminal → Grafana | | **Simulation de dérive** (séquence 5) : 300 URLs très différentes. Pendant l'attente (≈ 1 à 2 min), expliquer ce qu'est la dérive et pourquoi elle dégrade le modèle. |
| 6:30 | Grafana → MLflow | | La dérive passe au **rouge** et l'alerte « Dérive des données détectée » passe à **Firing**. Dans MLflow : un **nouveau run tagué `trigger = drift`** apparaît, le réentraînement automatique (#57). Il finit en `@challenger` : réentraîné sur les mêmes données, il n'a pas un meilleur F1. Le dire franchement : pour qu'un réentraînement change le champion, il faudra y ajouter les données de production et les signalements (piste d'amélioration). |
| 7:30 | Schéma | | Conclusion : reproductible (`docker compose up`), traçable (MLflow), sûr (l'API refuse un modèle incompatible), respectueux des données perso, surveillé (Evidently + Grafana). |

### Séquence 5 : simuler la dérive

Commande à lancer depuis la racine du repo (prête dans le terminal) :

```
uv run python -m phishing_detection.monitoring.simulate --predictions 300 --drift
```

Le service `drift` recalcule toutes les 60 s (`monitoring.interval_seconds`), puis Grafana
évalue l'alerte chaque minute : compter **jusqu'à 2 minutes**, et meubler avec l'explication de
la dérive. Ne pas lancer de calcul manuel (`python -m phishing_detection.monitoring.drift`) : il
tournerait en même temps que le service `drift` et pourrait lancer un second réentraînement.

- Le réentraînement automatique attend 1 h entre deux runs (`monitoring.retrain_cooldown_hours`) :
  si une dérive a été simulée moins d'une heure avant (répétition), il ne se relance pas.
  D'où la remise à zéro après la répétition (section 2).
- Ces prédictions simulées restent dans la base : relancer la démo demande de vider la table
  `predictions` (voir « 30 minutes avant »).

---

## 4. Plan B (si quelque chose casse)

| Problème | Réaction |
|----------|----------|
| Un service ne démarre pas | Ne pas déboguer en direct : passer à la **vidéo de secours** au moment correspondant. |
| Pastille « API hors ligne » | L'API ne répond pas : le dire calmement (« on a prévu ce cas »), puis vidéo. |
| Pastille « Modèle indisponible » (ambre) | L'API tourne mais refuse ou n'a pas de champion (ancien modèle à 13 features, ou `init` pas fini). En démo : passer à la vidéo ; à la répétition : `docker compose down -v` puis relancer. |
| Verdict différent de celui noté la veille | Le commenter : « le modèle est probabiliste » ; c'est l'occasion de montrer le bouton de signalement. |
| L'alerte ne se déclenche pas dans les 2 min | Ne pas lancer de calcul manuel (il ferait concurrence au service `drift`) : vérifier que le service `drift` tourne (`docker compose ps`), sinon montrer l'alerte dans la vidéo. |
| Pas d'Internet | Rien ne dépend d'Internet une fois les images Docker téléchargées et le premier `init` fait : tout préparer la veille. |

---

## 5. Vidéo de secours (3 à 4 min)

**Outil :** Xbox Game Bar (Windows, `Win + Alt + R`) ou OBS Studio. 1080p, son du micro activé.

**Contenu** (même ordre que la démo, en accéléré) :

1. 0:00 – 0:20 : schéma d'architecture.
2. 0:20 – 1:30 : les URLs dans le front (verdicts, « Pourquoi ? », signalement, URL masquée
   dans l'historique).
3. 1:30 – 2:10 : MLflow (runs, `@champion`, tags).
4. 2:10 – 3:20 : Grafana avant / après la simulation de dérive, alerte **Firing**, puis le run
   `trigger = drift` dans MLflow (couper l'attente au montage).
5. 3:20 – 3:40 : conclusion.

**Livraison :** fichier `demo-phishing-detection.mp4`, **pas dans Git** (trop lourd) : sur le
Drive de l'équipe + une copie locale sur l'ordinateur de démo et une clé USB.
Indiquer ici le lien une fois la vidéo enregistrée : _à compléter_.

---

## 6. Questions probables du jury (à préparer au TICKET-85)

- Pourquoi n'utiliser que des features calculées depuis le texte de l'URL ?
  (les colonnes HTML du dataset ne sont pas disponibles quand l'API reçoit une simple URL : C2)
- Pourquoi plusieurs sources de données ? (PhiUSIIL seul est biaisé : aucune URL légitime
  n'y a de chemin, donc le modèle apprend « chemin = phishing » ; voir section 1)
- Pourquoi avoir retiré `is_https` ? (trop liée à la source des données, et HTTPS ne prouve rien :
  les sites de phishing l'utilisent aussi, cf. URL 3)
- Pourquoi un gradient boosting plutôt qu'une régression logistique ? (meilleur F1 phishing
  dans la comparaison des notebooks ; explications toujours disponibles)
- Comment évitez-vous les fuites de données entre entraînement et test ?
  (découpage par domaine : aucun domaine partagé entre train, validation et test ; nettoyage
  appliqué au train seul)
- Que se passe-t-il quand le nouveau modèle est moins bon que le `@champion` ?
  (il reçoit l'alias `@challenger` ; l'API continue de servir le champion)
- Et si on déploie un modèle entraîné sur d'autres features ? (l'API le refuse au démarrage :
  noms, nombre et tag `feature_version` sont vérifiés)
- Que fait-on des données personnelles dans les URLs ? (masquées avant l'enregistrement ;
  le modèle prédit toujours sur l'URL complète)
- Quelle référence utilise Evidently ? (un échantillon de 5 000 URLs de **PhiUSIIL** (dataset
  v0), alors que le champion est entraîné sur les 4 sources de la v1 : la référence n'est donc
  pas exactement la distribution d'entraînement. À dire franchement ; piste : construire la
  référence à partir du dataset v1)
- Comment Evidently décide-t-il qu'une feature est en dérive ? (distance ou p-value selon la
  taille des données, seuil `drift_threshold` = 30 % des features pour l'ensemble)
- Pourquoi le réentraînement automatique ne change-t-il pas le champion ? (mêmes données, même
  graine → même F1 ; prochaine étape : réentraîner avec les données de production étiquetées
  par les signalements)
- Comment reproduire exactement un modèle ? (hash des données, commit, config dans chaque run)
