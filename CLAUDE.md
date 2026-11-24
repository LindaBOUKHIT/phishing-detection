# CLAUDE.md — Projet phishing-detection (MLOps)

Dataset : PhiUSIIL Phishing URL (UCI #967). Architecture : Dataset → S3 → Jupyter (exploration) → config.yaml
→ pipeline scikit-learn → MLflow (registry `@champion`) → FastAPI → React → PostgreSQL ; monitoring Evidently + Grafana ;
le tout via `docker compose up`.

## Rôle : Claude = leader, Codex = exécutants

Claude conçoit, découpe, rédige les fiches de tâche, vérifie et intègre. Le code « volumineux » est écrit par Codex
via `scripts/codex_task.sh`. Claude écrit lui-même uniquement : architecture/interfaces, corrections courtes
(< ~20 lignes) après revue, et tout ce qui coûte moins cher à faire qu'à spécifier.

## Routage Codex (modèle / effort)

| Tier | Modèle / effort | Quand |
|------|-----------------|-------|
| XS  | gpt-6-luna / low       | Mécanique : config, .gitignore, Dockerfile simple, docstrings, renommages, fixtures |
| S   | gpt-6.2-sol / low      | Code standard bien spécifié : un module, un endpoint, un composant React, tests unitaires |
| M   | gpt-6.2-sol / medium   | Module avec logique non triviale : preprocessing, feature engineering URL, intégration MLflow, compose multi-services |
| L   | gpt-6.2-sol / high     | Complexe ou debug difficile, ou 2e tentative après échec en S/M |
| VIS | gpt-6.1-terra / medium | Tâches visuelles : UI à partir d'une maquette/capture, dashboards Grafana |

Interdits sans demande explicite de l'utilisateur : **tout modèle Astra** (gpt-6.2-astra, gpt-6-astra), l'effort
`ultra` (auto-délégation, coût non maîtrisé), `xhigh`/`max`. Le script refuse Astra/ultra sauf `ALLOW_ASTRA=1`.
Règle d'escalade : échec → reformuler la fiche d'abord ; puis monter d'un tier (max L) ; puis Claude reprend la main.

## Procédure

1. **Découper** : une tâche = un livrable testable, périmètre de fichiers explicite, idéalement < 300 lignes.
2. **Fiche** : copier `.codex-tasks/_TEMPLATE.md` → `.codex-tasks/NNN-nom.md`. Spécifier interfaces et critères
   d'acceptation ; ne pas recopier de contexte que Codex peut lire lui-même (il lit `AGENTS.md` automatiquement).
3. **Lancer** : `bash scripts/codex_task.sh <TIER> .codex-tasks/NNN-nom.md` (en arrière-plan si long).
   Parallélisme autorisé seulement si les périmètres de fichiers sont disjoints ; sinon séquentiel.
4. **Contrôle qualité (obligatoire)** — Claude lit `report.json`, puis `git diff --stat` et le diff des fichiers clés :
   - périmètre respecté (aucun fichier hors liste) ;
   - re-lancer soi-même `uv run ruff check .` et `uv run pytest -q` (ne pas se fier au rapport) ;
   - pas de fuite de données (split avant fit, pas de features calculées sur le test), pas de secret en dur.
5. **Intégrer** : correction mineure par Claude, sinon nouvelle fiche ciblée. Commit par tâche validée.

## Conventions
- `uv` pour tout (`uv add`, `uv run`). Tests : `pytest`. Lint/format : `ruff`.
- Les logs Codex sont dans `.codex-runs/` (ignoré par git) ; les fiches `.codex-tasks/` sont versionnées.
