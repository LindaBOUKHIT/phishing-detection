# TICKET-85 — Scénario de présentation et démonstration

## Chronométrage proposé

Hypothèse : démo comprise dans les 10 minutes. Confirmer la consigne officielle. Le support initial d'environ 10 minutes doit être raccourci pour laisser 2 minutes à la démo.

| Temps | Contenu | Intervenant proposé |
| --- | --- | --- |
| 0:00–1:40 | Problème, dataset et features | Nassim |
| 1:40–3:10 | Architecture, données et pipeline | Membre 2 |
| 3:10–4:30 | MLflow et registre | Membre 3 |
| 4:30–5:45 | API et interface | Membre 4 |
| 5:45–7:00 | Monitoring et réentraînement | Membre 5 |
| 7:00–8:00 | Résultats, URL réelles, limites et Scrum | Nassim |
| 8:00–10:00 | Démonstration | Responsable à désigner |

Répartition indicative : confirmer les noms et responsabilités à cinq. Pendant la répétition, viser une marge de 15 à 30 secondes.

## Avant la démo

- Vérifier la branche et le commit effectivement présentés.
- Démarrer les services selon le README du projet et le fichier Compose réellement utilisé. Vérifier l'état avec `docker compose ps` depuis le bon projet Compose.
- Vérifier la disponibilité de MLflow, du stockage, de l'API et de l'interface.
- Identifier la version du modèle effectivement servie et sa compatibilité avec les 12 features v2.
- Préparer les onglets et un rapport de monitoring déjà généré.
- Vérifier les exemples de saisie, les résultats obtenus et une entrée invalide.
- Utiliser des exemples de test sans données personnelles ; privilégier des URL synthétiques sur domaines réservés et expliquer leur statut de test. Ne jamais visiter les adresses de phishing ni cliquer dessus.
- Préparer des captures de secours anonymisées ; aucun secret, token ou URL malveillante brute visible.

## Démonstration de 2 minutes

| Temps relatif | Action | Commentaire oral |
| --- | --- | --- |
| 0:00–0:15 | Montrer l'interface | L'utilisateur soumet une URL sous forme de texte. |
| 0:15–0:35 | Exemple de test à comportement légitime | L'API calcule les features et renvoie la classe et le score. |
| 0:35–0:55 | Exemple de test à comportement phishing | Le modèle analyse la chaîne sans visiter la cible. |
| 0:55–1:20 | MLflow | Les expériences et modèles sont versionnés et comparables. |
| 1:20–1:45 | Monitoring | Les distributions récentes sont comparées à une référence. |
| 1:45–2:00 | Conclusion | La chaîne MLOps est intégrée ; la robustesse externe reste à améliorer. |

Les exemples choisis illustrent le fonctionnement, pas la performance globale. Ne pas promettre un résultat de prédiction avant l'avoir testé sur la version effectivement servie. Une erreur de classification n'est pas nécessairement un bug logiciel.

## Questions de résilience à vérifier

| Situation | Comportement attendu / à confirmer |
| --- | --- |
| MLflow indisponible | Vérifier si le modèle déjà chargé reste disponible ; sinon erreur explicite. |
| Modèle incompatible | Refuser son chargement ; vérifier le comportement réel de l'API. |
| Dataset dupliqué ou modifié | Contrôles de validation et de hash. |
| Challenger moins performant | Conserver le champion selon la règle de promotion configurée. |
| Données sensibles dans une URL | Vérifier masquage et absence de conservation en clair dans les journaux concernés. |
| Trafic important | Mesurer la capacité avant d'annoncer un niveau de charge supporté. |
| Drift | Alerte et réentraînement éventuel selon les conditions configurées. |
| Docker arrêté | Indisponibilité des services conteneurisés concernés. |
| Aucun modèle valide | Erreur explicite plutôt qu'une prédiction inventée. |

## Plan de secours

Si la démo échoue, ne pas perdre plusieurs minutes à déboguer devant le jury. Montrer les captures locales validées, expliquer ce qui n'a pas fonctionné et présenter les résultats déjà obtenus. Ne pas faire passer une capture pour une démo en direct.
