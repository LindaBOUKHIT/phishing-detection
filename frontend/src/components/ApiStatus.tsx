import { useEffect, useState } from 'react'
import { getHealth } from '../api'

type State = { kind: 'checking' } | { kind: 'up'; version: string | null } | { kind: 'down' }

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
            setState(health.ok ? { kind: 'up', version: health.modelVersion } : { kind: 'down' }),
        )
        .catch(() => active && setState({ kind: 'down' }))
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
