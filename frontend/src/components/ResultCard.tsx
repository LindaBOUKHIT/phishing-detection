import type { PredictResponse } from '../types'
import { Explanations } from './Explanations'
import { FeedbackButton } from './FeedbackButton'

// Même valeur que inference.phishing_threshold dans config.yaml (C3).
const PHISHING_THRESHOLD = 0.5

// Une version du registre MLflow est un entier ; sinon modèle de démo ou de simulation.
function isRegistryVersion(version: string): boolean {
  return /^\d+$/.test(version)
}

export function ResultCard({ result }: { result: PredictResponse }) {
  const isPhishing = result.label === 'phishing'
  const percent = Math.round(result.proba_phishing * 100)

  return (
    <section className={`result ${result.label}`} aria-live="polite">
      <div className="result-head">
        <span className="result-icon" aria-hidden="true">
          {isPhishing ? '!' : '✓'}
        </span>
        <div className="result-title">
          <h2 className="verdict">{isPhishing ? 'Phishing' : 'Légitime'}</h2>
          <p className="advice">
            {isPhishing
              ? 'Ne saisissez pas vos identifiants sur ce site.'
              : 'Ce site semble sûr. Restez tout de même vigilant.'}
          </p>
        </div>
        <div className="result-score">
          <span className="percent">{percent} %</span>
          <span className="percent-label">probabilité de phishing</span>
        </div>
      </div>

      <div
        className="gauge"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label="Probabilité de phishing"
      >
        <div className="gauge-fill" style={{ width: `${percent}%` }} />
        <div className="gauge-threshold" style={{ left: `${PHISHING_THRESHOLD * 100}%` }} />
      </div>
      <p className="gauge-caption">Seuil de décision : {PHISHING_THRESHOLD * 100} %</p>

      <Explanations explanations={result.explanations} label={result.label} />

      <p className="meta">
        <span className="meta-url">{result.url}</span>
        <span>
          Modèle {result.model_version}
          {result.prediction_id !== null && ` · prédiction n° ${result.prediction_id}`}
          {!isRegistryVersion(result.model_version) && (
            <span
              className="demo-badge"
              title="Ce modèle ne vient pas du registre MLflow : le verdict sert uniquement à la démonstration."
            >
              Modèle de démonstration
            </span>
          )}
        </span>
      </p>

      {/* Sans identifiant (API d'avant TICKET-74), rien à signaler. */}
      {result.prediction_id !== null && <FeedbackButton predictionId={result.prediction_id} />}
    </section>
  )
}
