# Interface React (bloc FRONT)

Vite + React + TypeScript. Maquette : [`docs/maquette/`](../docs/maquette/).

## Lancer en local

```
cd frontend
npm install
npm run dev
```

Puis ouvrir http://localhost:5173.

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
| `src/api.ts` | appels à l'API ; pour l'instant une réponse en dur (TICKET-49), vrai `POST /predict` au TICKET-50 |
| `src/App.tsx` | formulaire URL + affichage du résultat |
