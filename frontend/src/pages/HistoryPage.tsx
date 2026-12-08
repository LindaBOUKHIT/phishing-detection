import { useCallback, useEffect, useState } from 'react'
import { ApiError, getHistory } from '../api'
import { FeedbackButton } from '../components/FeedbackButton'
import type { HistoryItem, Label } from '../types'

const LIMIT = 20

type Filter = 'all' | Label

const FILTERS: { value: Filter; label: string }[] = [
  { value: 'all', label: 'Tous' },
  { value: 'phishing', label: 'Phishing' },
  { value: 'legitimate', label: 'Légitimes' },
]

const dateFormat = new Intl.DateTimeFormat('fr-FR', {
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
})

function formatDate(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : dateFormat.format(date)
}

export function HistoryPage() {
  const [items, setItems] = useState<HistoryItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState<Filter>('all')

  const fetchHistory = useCallback(
    () =>
      getHistory(LIMIT)
        .then(setItems)
        .catch((err: unknown) =>
          setError(err instanceof ApiError ? err.message : 'Erreur inattendue. Réessayez.'),
        )
        .finally(() => setLoading(false)),
    [],
  )

  // Chargement à l'ouverture de la page (loading vaut déjà true).
  useEffect(() => {
    void fetchHistory()
  }, [fetchHistory])

  function load() {
    setLoading(true)
    setError(null)
    void fetchHistory()
  }

  const counts: Record<Filter, number> = {
    all: items?.length ?? 0,
    phishing: items?.filter((item) => item.label === 'phishing').length ?? 0,
    legitimate: items?.filter((item) => item.label === 'legitimate').length ?? 0,
  }
  const visible = items?.filter((item) => filter === 'all' || item.label === filter) ?? []

  return (
    <>
      <div className="history-head">
        <div>
          <h1 className="page-title">Historique</h1>
          <p className="subtitle left">Les {LIMIT} dernières URLs analysées.</p>
        </div>
        <button type="button" className="secondary" onClick={load} disabled={loading}>
          ↻ Actualiser
        </button>
      </div>

      {error && (
        <div className="api-error" role="alert">
          <strong>Historique indisponible.</strong> {error}
          <button type="button" onClick={load}>
            Réessayer
          </button>
        </div>
      )}

      {loading && items === null && <div className="history skeleton" aria-hidden="true" />}

      {!error && items !== null && items.length === 0 && (
        <p className="history-empty">
          Aucune analyse pour l'instant. Testez une URL depuis l'onglet <a href="#/">Analyser</a>.
        </p>
      )}

      {!error && items !== null && items.length > 0 && (
        <div className="history-filters" role="group" aria-label="Filtrer par verdict">
          {FILTERS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              className={`chip ${value}`}
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
            >
              {label} <span className="chip-count">{counts[value]}</span>
            </button>
          ))}
        </div>
      )}

      {!error && items !== null && items.length > 0 && visible.length === 0 && (
        <p className="history-empty">Aucune analyse avec ce verdict parmi les {LIMIT} dernières.</p>
      )}

      {!error && visible.length > 0 && (
        <table className="history" aria-busy={loading}>
          <thead>
            <tr>
              <th scope="col">URL</th>
              <th scope="col">Verdict</th>
              <th scope="col">Proba phishing</th>
              <th scope="col">Date</th>
              <th scope="col">
                <span className="visually-hidden">Signalement</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {visible.map((item, index) => (
              <tr key={item.prediction_id ?? index}>
                <td className="history-url" title={item.url}>
                  {item.url}
                </td>
                <td>
                  <span className={`badge ${item.label}`}>
                    {item.label === 'phishing' ? 'Phishing' : 'Légitime'}
                  </span>
                </td>
                <td className="history-proba">{Math.round(item.proba_phishing * 100)} %</td>
                <td className="history-date">{formatDate(item.created_at)}</td>
                <td className="history-feedback">
                  {item.prediction_id !== null && (
                    <FeedbackButton predictionId={item.prediction_id} compact />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
