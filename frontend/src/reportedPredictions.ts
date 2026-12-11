// Prédictions déjà signalées comme fausses (POST /feedback), partagées entre la page
// Analyser et l'Historique : une même prediction_id ne se signale qu'une fois.
// Gardées dans le localStorage pour survivre à un rechargement de la page ; si le
// navigateur le refuse (mode privé strict), on se rabat sur la mémoire de l'onglet.

const STORAGE_KEY = 'phishing-detection:reported-predictions'

let memory: Set<number> | null = null
const listeners = new Set<() => void>()

function load(): Set<number> {
  if (memory) return memory
  memory = new Set()
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    const ids: unknown = raw ? JSON.parse(raw) : []
    if (Array.isArray(ids)) {
      for (const id of ids) if (Number.isInteger(id)) memory.add(id)
    }
  } catch {
    // localStorage indisponible ou contenu illisible : on repart d'un ensemble vide.
  }
  return memory
}

export function isReported(predictionId: number): boolean {
  return load().has(predictionId)
}

export function markReported(predictionId: number): void {
  const ids = load()
  if (ids.has(predictionId)) return
  ids.add(predictionId)
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify([...ids]))
  } catch {
    // Pas de persistance possible : le signalement reste connu jusqu'à la fermeture de l'onglet.
  }
  for (const listener of listeners) listener()
}

/**
 * Prévient `listener` à chaque nouveau signalement (useSyncExternalStore) : la page Analyser,
 * qui reste montée, voit ainsi un signalement fait depuis l'Historique, et inversement.
 * Renvoie la fonction de désabonnement.
 */
export function subscribeReported(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Pour les tests : oublie l'état chargé en mémoire. */
export function resetReportedCache(): void {
  memory = null
}
