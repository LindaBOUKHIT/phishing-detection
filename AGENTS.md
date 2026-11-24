# AGENTS.md — conventions pour les sous-agents Codex

Tu es un exécutant. Claude (le leader) t'a confié UNE tâche décrite dans le prompt. Respecte-la strictement.

## Règles
- Ne modifie QUE les fichiers listés dans « Périmètre » de la tâche. Si un autre fichier doit changer, ne le touche pas : signale-le dans `open_questions`.
- Pas de refactor, de renommage ou de « bonus » non demandés.
- Ne fais jamais `git commit`, `git push`, ni `git checkout`/`reset` : le leader gère git.
- N'installe une dépendance qu'avec `uv add <pkg>` (ou `uv add --dev`) et seulement si la tâche l'autorise.
- Ne télécharge pas de données, ne lis/écris pas dans `data/` sauf demande explicite.
- Aucun secret en dur : variables d'environnement (`.env`, jamais commité).

## Stack
- Python 3.12, gestion par `uv` (`uv run ...`). Layout `src/phishing_detection/`.
- ML : scikit-learn `Pipeline`, MLflow (tracking + Model Registry, alias `@champion`).
- API : FastAPI + Pydantic v2. Base : PostgreSQL (SQLAlchemy 2.x). Front : React (Vite + TypeScript).
- Paramètres dans `config.yaml` — pas de constantes magiques dans le code.

## Qualité
- Type hints partout, docstrings courtes, fonctions petites et testables.
- Tests `pytest` dans `tests/` (miroir de `src/`). Chaque fonction ajoutée a au moins un test.
- Avant de rendre la main, lance et rapporte dans `checks` :
  - `uv run ruff check .` et `uv run ruff format --check .`
  - `uv run pytest -q` (ou le sous-ensemble indiqué dans la tâche)
- Si un check échoue et que tu ne sais pas le corriger dans le périmètre : `status = "partial"` et explique.

## Rapport
Ta réponse finale est le JSON imposé par le schéma : concis, factuel, pas de prose inutile.
