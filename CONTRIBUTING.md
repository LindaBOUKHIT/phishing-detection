# Contribuer au projet

## Installer le projet
```
uv sync
uv run pre-commit install
```

## Travailler sur un ticket
1. Partir de `dev` à jour : `git switch dev` puis `git pull`.
2. Créer une branche par ticket : `feat/TICKET-NN-description`
   (`fix/` pour une correction, `docs/` pour de la documentation).
3. Écrire des commits de la forme `TICKET-NN: ce qui a été fait`.
4. Avant de pousser : `uv run ruff check .` et `uv run pytest`.

## Pull request
- Toujours vers `dev`, jamais directement vers `main`.
- Le titre commence par `TICKET-NN`.
- Il faut 1 relecteur pour fusionner.

## Lien avec Jira
L'application « GitHub for Atlassian » est installée sur le projet. La clé
`TICKET-NN` dans le nom de la branche, le commit ou le titre de la PR
fait apparaître ce travail dans le ticket Jira.

## Secrets
Ne jamais commiter de mot de passe ni de clé. Ils vont dans `.env`
(non versionné). Le modèle à suivre est `.env.example`.
