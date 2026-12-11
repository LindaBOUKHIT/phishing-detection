import { useEffect, useState } from 'react'
import { ApiError, getHealth } from '../api'

// down : l'API ne répond pas ; degraded : elle répond mais n'a pas de modèle chargé
// (503 sur /health, ou ancien format { status: 'degraded' }).
type State =
  | { kind: 'checking' }
  | { kind: 'up'; version: string | null }
  | { kind: 'degraded' }
  | { kind: 'down' }

const REFRESH_MS = 30_000

// Pastille d'état de l'API (GET /health), rafraîchie toutes les 30 s.
export function ApiStatus() {
  const [state, setState] = useState<State>({ kind: 'checking' })

  useEffect(() => {
    let active = true
    const check = () =>
      getHealth()
        .then(
          (health) =>
            active &&
            setState(
              health.ok ? { kind: 'up', version: health.modelVersion } : { kind: 'degraded' },
            ),
        )
        .catch(
          (err) =>
            active &&
            setState({
              kind:
                err instanceof ApiError && err.kind === 'model_unavailable' ? 'degraded' : 'down',
            }),
        )
    void check()
    const timer = window.setInterval(check, REFRESH_MS)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  const text =
    state.kind === 'checking'
      ? 'Connexion…'
      : state.kind === 'down'
        ? 'API hors ligne'
        : state.kind === 'degraded'
          ? 'Modèle indisponible'
          : state.version
            ? `Modèle ${/^\d+$/.test(state.version) ? 'v' : ''}${state.version}`
            : 'API en ligne'

  return (
    <span
      className={`api-status ${state.kind}`}
      role="status"
      title={`État de l'API de prédiction : ${text}`}
    >
      <span className="api-status-dot" aria-hidden="true" />
      <span className="api-status-text">{text}</span>
    </span>
  )
}
