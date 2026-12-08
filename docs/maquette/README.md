# Maquette de l'interface (TICKET-48)

Deux écrans, à valider par l'équipe avant de coder le front (TICKET-49).

| Écran | Fichier | Contenu |
|-------|---------|---------|
| 1. Analyser | [01-analyse.svg](01-analyse.svg) | Saisie de l'URL, verdict coloré, probabilité en %, « Pourquoi ? » (3 explications), bouton « Le modèle s'est trompé » |
| 2. Historique | [02-historique.svg](02-historique.svg) | Tableau des 20 dernières analyses : URL, verdict, %, date |

## Choix

- **Données affichées** = contrat C5 : `label`, `proba_phishing`, `model_version`, `prediction_id`,
  `explanations` (vide jusqu'au sprint 3 : la section « Pourquoi ? » est alors masquée).
- **Couleurs** : rouge `#d93a3a` pour phishing, vert `#1f9d55` pour légitime, bleu `#3557d6` pour l'action.
- **États** : chargement (bouton désactivé + indicateur), erreur API (bandeau), URL invalide (message sous le champ).
- **Mobile** : même ordre de lecture sur une colonne ; l'historique passe en liste de cartes.

## Correspondance avec les tickets

| Élément | Ticket |
|---------|--------|
| ① Champ + bouton | TICKET-49, TICKET-50 |
| ② Verdict, couleur, %, états, mobile | TICKET-65 |
| ③ « Pourquoi ? » | TICKET-73 (après TICKET-72 côté API) |
| ④ « Le modèle s'est trompé » → `POST /feedback` | TICKET-75 (après TICKET-74) |
| ⑤ Page historique → `GET /history` | TICKET-75 (après TICKET-74) |

## Points à valider au daily

1. Deux onglets (Analyser / Historique) plutôt qu'une seule page : OK ?
2. Afficher le seuil (50 %) sur la jauge : utile ou trop technique pour le jury ?
3. Le bouton « Le modèle s'est trompé » envoie `correct: false` sans demander confirmation : OK ?
