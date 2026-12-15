import { useState } from 'react'
import { ApiError, predict } from '../api'
import { Icon, type IconName } from '../components/Icon'
import { ResultCard } from '../components/ResultCard'
import { UrlForm } from '../components/UrlForm'
import type { PredictResponse } from '../types'
import { validateUrl } from '../validation'

// Ce que fait (et ne fait pas) le service : affiché tant qu'aucune analyse n'est en cours.
const HIGHLIGHTS: { icon: IconName; title: string; text: string }[] = [
  {
    icon: 'eyeOff',
    title: 'Sans ouvrir la page',
    text: "Seul le texte de l'adresse est analysé : aucun risque de charger un site piégé.",
  },
  {
    icon: 'sparkles',
    title: 'Un verdict expliqué',
    text: 'Chaque réponse indique les éléments de l’URL qui ont le plus pesé.',
  },
  {
    icon: 'layersStack',
    title: 'Un modèle versionné',
    text: 'Le modèle en production est le « champion » du registre MLflow.',
  },
]

export function AnalyzePage() {
  const [url, setUrl] = useState('')
  const [result, setResult] = useState<PredictResponse | null>(null)
  const [apiError, setApiError] = useState<string | null>(null)
  const [validationError, setValidationError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  function handleChange(value: string) {
    setUrl(value)
    setValidationError(null)
  }

  async function handleSubmit() {
    if (loading) return
    const invalid = validateUrl(url)
    if (invalid) {
      setValidationError(invalid)
      return
    }
    setLoading(true)
    setApiError(null)
    setResult(null)
    try {
      setResult(await predict(url.trim()))
    } catch (err) {
      if (err instanceof ApiError && err.kind === 'invalid_url') {
        setValidationError(err.message)
      } else {
        setApiError(err instanceof ApiError ? err.message : 'Erreur inattendue. Réessayez.')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <>
      <section className="hero">
        <p className="eyebrow">
          <Icon name="shield" size={14} />
          Détection par apprentissage automatique
        </p>
        <h1>
          Cette URL est-elle <span className="accent">du phishing</span>&nbsp;?
        </h1>
        <p className="subtitle">
          Collez une adresse : le modèle l'évalue en quelques millisecondes et explique son verdict.
        </p>

        <UrlForm
          url={url}
          onChange={handleChange}
          onSubmit={handleSubmit}
          loading={loading}
          validationError={validationError}
        />
      </section>

      {loading && <div className="result skeleton" aria-hidden="true" />}
      {apiError && (
        <div className="api-error" role="alert">
          <strong>Analyse impossible.</strong> {apiError}
          <button type="button" onClick={handleSubmit}>
            Réessayer
          </button>
        </div>
      )}
      {/* key : un nouveau résultat remet le bouton de feedback à zéro. */}
      {result && <ResultCard key={result.prediction_id ?? result.url} result={result} />}

      {!result && !loading && !apiError && (
        <ul className="highlights">
          {HIGHLIGHTS.map(({ icon, title, text }) => (
            <li key={title}>
              <span className="highlight-icon">
                <Icon name={icon} size={20} />
              </span>
              <strong>{title}</strong>
              <span>{text}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
