# Interface React (bloc FRONT)

Vite + React + TypeScript. Maquette : [`docs/maquette/`](../docs/maquette/).

## Lancer en local

```
cd frontend
npm install
npm run dev
```

Puis ouvrir http://localhost:5173.

## Adresse de l'API

Le front appelle `POST {VITE_API_URL}/predict`. Par défaut `VITE_API_URL=http://localhost:8000`.
Pour la changer : copier `.env.example` en `.env.local` et modifier la valeur.

L'API doit autoriser l'origine du front (CORS). Côté FastAPI :

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # à mettre dans config.yaml
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
```

## Messages affichés

| Situation | Message |
|-----------|---------|
| API arrêtée ou pas de réponse en 10 s | « L'API ne répond pas… » |
| `422` (URL vide, invalide ou trop longue) | « Cette URL n'est pas valide… » |
| `503` (pas de modèle `@champion`) | « Le modèle n'est pas encore disponible… » |
| autre code d'erreur | « Erreur de l'API (code N)… » |

## Commandes

| Commande | Rôle |
|----------|------|
| `npm run dev` | serveur de développement |
| `npm run build` | vérification TypeScript + build de production dans `dist/` |
| `npm run lint` | lint (oxlint) |

## Organisation

| Fichier | Rôle |
|---------|------|
| `src/types.ts` | types de la réponse de l'API (contrat C5) |
| `src/api.ts` | appel `POST /predict` et traduction des erreurs en messages lisibles |
| `src/App.tsx` | page principale : état (chargement, erreurs, résultat) |
| `src/components/` | `Header`, `UrlForm` (champ, exemples, erreur sous le champ), `ResultCard` (verdict, %, jauge), `Explanations` (« Pourquoi ? », TICKET-73) |
| `src/validation.ts` | vérifications de l'URL avant l'appel à l'API |
| `src/index.css` | couleurs de la maquette (variables CSS) |
