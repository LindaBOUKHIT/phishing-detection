import { useState } from 'react'
import { ApiError, predict } from '../api'
import { ResultCard } from '../components/ResultCard'
import { UrlForm } from '../components/UrlForm'
import type { PredictResponse } from '../types'
import { validateUrl } from '../validation'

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
      <h1>Cette URL est-elle du phishing&nbsp;?</h1>
      <p className="subtitle">Le modèle analyse le texte de l'adresse, sans ouvrir la page.</p>

      <UrlForm
        url={url}
        onChange={handleChange}
        onSubmit={handleSubmit}
        loading={loading}
        validationError={validationError}
      />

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
    </>
  )
}
