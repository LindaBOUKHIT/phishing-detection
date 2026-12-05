# Script de démo (TICKET-84)

> **Version 1, à compléter.** Écrite avant que tous les blocs soient finis : les parties
> marquées 🚧 (MLflow, compose complet, explications) sont à vérifier et ajuster à la
> répétition générale (TICKET-85).

**Durée visée :** 8 minutes de démo en direct, dans les 20 minutes de soutenance.
**Fil rouge :** « une URL arrive → le modèle répond et explique → la prédiction est enregistrée
→ on surveille la production → on sait quand réentraîner ».

---

## 1. Les 3 URLs de la démo

| # | Type | URL | Ce qu'on veut montrer |
|---|------|-----|------------------------|
| 1 | **Légitime** | `https://fr.wikipedia.org/wiki/Hameçonnage` | carte **verte**, faible probabilité |
| 2 | **Phishing évident** | `http://paypa1-secure-login.com/verify` | carte **rouge**, forte probabilité, 3 raisons |
| 3 | **Piégeuse** | `https://www.paypal.com.secure-account-update.info/login` | le vrai nom de marque est au début, mais le domaine réel est `secure-account-update.info` : HTTPS ne suffit pas |

- Les URLs 2 et 3 sont **inventées** pour la démo : ne pas les ouvrir dans un navigateur.
- ⚠️ **À vérifier la veille avec le modèle `@champion` final** : le verdict de l'URL 3 dépend des
  features retenues (TICKET-54). Si le modèle la classe « légitime », c'est aussi intéressant
  à montrer (limite du modèle → bouton « Le modèle s'est trompé »), mais il faut le savoir avant.
- Les URLs sont aussi dans les boutons « Exemples » sous le champ : à mettre à jour dans
  `frontend/src/components/UrlForm.tsx` pour qu'elles correspondent à ce tableau.

---

## 2. Préparation (la veille et 30 min avant)

### La veille

- [ ] Code gelé : `main` à jour, tag `v1.0` (TICKET-86).
- [ ] Sur la machine de démo, depuis un clone propre : `docker compose up` 🚧 (compose final,
      TICKET-81) → tous les services démarrent sans erreur.
- [ ] Tester les 3 URLs et **noter les verdicts et pourcentages** obtenus.
- [ ] Vérifier que le rapport Evidently s'ouvre (`reports/drift_report.html`).
- [ ] Enregistrer la vidéo de secours (section 5) et la copier **hors ligne** sur 2 supports
      (ordinateur de démo + clé USB).

### 30 minutes avant

- [ ] Lancer `docker compose up -d` et attendre que tout soit prêt (`docker compose ps`).
- [ ] Vider les tables pour un historique propre, puis faire **5 à 10 analyses d'URLs
      variées** pour que l'historique et Grafana ne soient pas vides :
      ```
      docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "TRUNCATE predictions, feedback, drift RESTART IDENTITY"'
      ```
      (avec le compose du monitoring seul : ajouter `-f monitoring/docker-compose.yml --env-file .env`
      après `docker compose` ; la table `feedback` n'existe qu'une fois le TICKET-74 fait.)
- [ ] Ouvrir les onglets dans cet ordre :
  1. le front React : http://localhost:5173 🚧 (port du compose final)
  2. MLflow : http://localhost:5000 🚧, page du modèle `phishing-url-classifier`
  3. Grafana : http://localhost:3000, tableau de bord « Phishing Detection : monitoring »
  4. le schéma d'architecture : `docs/images/architecture.png`
- [ ] Préparer un terminal à la racine du repo avec la commande de la séquence 5 déjà tapée.
- [ ] Désactiver les notifications, zoom du navigateur à 125 %, mode « ne pas déranger ».

---

## 3. Déroulé minute par minute

| Temps | Écran | Qui parle | Ce qu'on fait / dit |
|-------|-------|-----------|---------------------|
| 0:00 | Schéma d'architecture | | Rappel du parcours d'une URL : S3 → pipeline → MLflow → FastAPI → React → PostgreSQL → Evidently/Grafana. « On va suivre une URL de bout en bout. » |
| 0:45 | Front, onglet Analyser | | **URL 1 (légitime)** : clic sur l'exemple, « Analyser ». Montrer la carte verte, le %, la jauge et le seuil de 50 %. |
| 1:30 | Front | | **URL 2 (phishing)** : carte rouge, % élevé. Lire la section **« Pourquoi ? »** : les 3 raisons viennent de l'API (TICKET-72). 🚧 |
| 2:30 | Front | | **URL 3 (piégeuse)** : expliquer le piège du sous-domaine. Selon le verdict noté la veille : « le modèle l'a vu » ou « le modèle s'est trompé » → clic sur **« Le modèle s'est trompé »** (le retour est enregistré dans la table `feedback`). |
| 3:30 | Front, onglet Historique | | Les analyses qu'on vient de faire sont là : chaque prédiction est enregistrée dans PostgreSQL. « Ces données servent au monitoring et au réentraînement. » |
| 4:00 | MLflow 🚧 | | Montrer les runs (métriques `accuracy`, `f1`, tags `data_hash`, `git_commit`), puis le modèle enregistré et l'alias **`@champion`** servi par l'API. Expliquer la règle de promotion N vs N-1 et les seuils de `config.yaml`. |
| 5:00 | Grafana | | Tableau de bord : nombre de prédictions, part de phishing, dérive au dernier calcul (vert). « Evidently compare en continu la production aux données d'entraînement. » |
| 5:45 | Terminal → Grafana | | **Simulation de dérive** (séquence 5) : on envoie 300 URLs très différentes. Pendant l'attente (≈ 1 à 2 min), expliquer ce qu'est la dérive et pourquoi elle dégrade le modèle. |
| 7:00 | Grafana | | La dérive passe au **rouge (100 %)** et l'alerte « Dérive des données détectée » passe à **Firing**. Ouvrir le rapport Evidently pour une feature. 🚧 Si le TICKET-77 est fait : montrer le réentraînement déclenché. |
| 7:45 | Schéma | | Conclusion : reproductible (`docker compose up`), traçable (MLflow), surveillé (Evidently + Grafana). |

### Séquence 5 : simuler la dérive

Commande à lancer depuis la racine du repo (prête dans le terminal) :

```
uv run python -m phishing_detection.monitoring.simulate --predictions 300 --drift
```

Le service `drift` recalcule toutes les 60 s (`monitoring.interval_seconds`), puis Grafana
évalue l'alerte chaque minute : compter **jusqu'à 2 minutes**. Pour aller plus vite, lancer
un calcul immédiat :

```
uv run python -m phishing_detection.monitoring.drift
```

⚠️ Ces prédictions simulées restent dans la base : relancer la démo demande de vider la table
`predictions` (voir « 30 minutes avant »).

---

## 4. Plan B (si quelque chose casse)

| Problème | Réaction |
|----------|----------|
| Un service ne démarre pas | Ne pas déboguer en direct : passer à la **vidéo de secours** au moment correspondant. |
| L'API ne répond pas | Le front affiche « L'API ne répond pas » : le dire calmement (« on a prévu ce cas »), puis vidéo. |
| Verdict différent de celui noté la veille | Le commenter : « le modèle est probabiliste » ; c'est l'occasion de montrer le bouton de feedback. |
| L'alerte ne se déclenche pas dans les 2 min | Lancer le calcul immédiat (séquence 5), sinon montrer la capture d'écran de l'alerte (dans la vidéo). |
| Pas d'Internet | Rien ne dépend d'Internet une fois les images Docker téléchargées : les télécharger la veille. |

---

## 5. Vidéo de secours (3 à 4 min)

**Outil :** Xbox Game Bar (Windows, `Win + Alt + R`) ou OBS Studio. 1080p, son du micro activé.

**Contenu** (même ordre que la démo, en accéléré) :

1. 0:00 – 0:20 : schéma d'architecture.
2. 0:20 – 1:30 : les 3 URLs dans le front (verdicts, « Pourquoi ? », bouton de feedback).
3. 1:30 – 1:50 : onglet Historique.
4. 1:50 – 2:30 : MLflow (runs, `@champion`). 🚧
5. 2:30 – 3:30 : Grafana avant / après la simulation de dérive, alerte **Firing**
   (couper l'attente au montage).
6. 3:30 – 3:45 : conclusion.

**Livraison :** fichier `demo-phishing-detection.mp4`, **pas dans Git** (trop lourd) : sur le
Drive de l'équipe + une copie locale sur l'ordinateur de démo et une clé USB.
Indiquer ici le lien une fois la vidéo enregistrée : _à compléter_.

---

## 6. Questions probables du jury (à préparer au TICKET-85)

- Pourquoi n'utiliser que des features calculées depuis le texte de l'URL ?
  (les colonnes HTML du dataset ne sont pas disponibles quand l'API reçoit une simple URL : C2)
- Comment évitez-vous les fuites de données entre entraînement et test ?
- Que se passe-t-il quand le nouveau modèle est moins bon que le `@champion` ?
- Comment Evidently décide-t-il qu'une feature est en dérive ? (distance ou p-value selon la
  taille des données, seuil `drift_threshold` pour l'ensemble)
- Comment reproduire exactement un modèle ? (hash des données, commit, config dans chaque run)
