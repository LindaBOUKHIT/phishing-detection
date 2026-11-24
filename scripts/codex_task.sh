#!/usr/bin/env bash
# Délègue une tâche à un sous-agent Codex.
# Usage : scripts/codex_task.sh <tier> <task_file.md> [sandbox]
#   tier    : XS | S | M | L | VIS   (voir CLAUDE.md, section "Routage Codex")
#   sandbox : workspace-write (défaut) | read-only
# Sortie   : .codex-runs/<id>/report.json (rapport structuré) + log.txt (log complet)
set -euo pipefail

TIER="${1:?tier requis (XS|S|M|L|VIS)}"
TASK="${2:?fichier de tâche requis}"
SANDBOX="${3:-workspace-write}"

case "$TIER" in
  XS)  MODEL="gpt-6-luna";    EFFORT="low"    ;;  # trivial, mécanique
  S)   MODEL="gpt-6.2-sol";   EFFORT="low"    ;;  # code standard bien spécifié
  M)   MODEL="gpt-6.2-sol";   EFFORT="medium" ;;  # module complet, logique non triviale
  L)   MODEL="gpt-6.2-sol";   EFFORT="high"   ;;  # complexe / debug / 2e tentative
  VIS) MODEL="gpt-6.1-terra"; EFFORT="medium" ;;  # tâches visuelles (UI, captures, dashboards)
  *) echo "tier inconnu: $TIER" >&2; exit 2 ;;
esac

# Garde-fou : jamais Astra, jamais 'ultra' (auto-délégation = coût non maîtrisé).
if [[ "$MODEL" == *astra* || "$EFFORT" == "ultra" ]] && [[ "${ALLOW_ASTRA:-0}" != "1" ]]; then
  echo "Refusé : modèle Astra / effort ultra interdits sans accord explicite." >&2; exit 3
fi

# Chemin du CLI : CODEX_BIN, sinon CODEX_CLI_PATH écrit par l'app Codex dans ~/.codex/config.toml
CX="${CODEX_BIN:-}"
if [[ -z "$CX" ]]; then
  WIN="$(grep -m1 "^CODEX_CLI_PATH" "$HOME/.codex/config.toml" | cut -d"'" -f2)"
  CX="$(cygpath -u "$WIN" 2>/dev/null || echo "$WIN")"
fi
[[ -x "$CX" ]] || { echo "codex.exe introuvable (définir CODEX_BIN)" >&2; exit 4; }

ROOT="$(git rev-parse --show-toplevel)"
ID="$(date +%Y%m%d-%H%M%S)-$(basename "$TASK" .md)"
RUN="$ROOT/.codex-runs/$ID"; mkdir -p "$RUN"
cp "$TASK" "$RUN/task.md"

echo "[codex] $ID → $MODEL/$EFFORT ($SANDBOX)"
set +e
"$CX" exec -m "$MODEL" -c "model_reasoning_effort=\"$EFFORT\"" \
  -s "$SANDBOX" -C "$ROOT" --ephemeral \
  --output-schema "$ROOT/scripts/codex_report.schema.json" \
  -o "$RUN/report.json" - < "$TASK" > "$RUN/log.txt" 2>&1
CODE=$?
set -e
grep -A1 -i "tokens used" "$RUN/log.txt" | tail -1 | sed 's/^/[codex] tokens: /' || true
echo "[codex] exit=$CODE  report=$RUN/report.json"
cat "$RUN/report.json" 2>/dev/null || tail -20 "$RUN/log.txt"
exit $CODE
