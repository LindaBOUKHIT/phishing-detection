import type { PredictResponse } from '../types'
import { Explanations } from './Explanations'
import { FeedbackButton } from './FeedbackButton'
import { Icon } from './Icon'

// Même valeur que inference.phishing_threshold dans config.yaml (C3).
const PHISHING_THRESHOLD = 0.5

// Une version du registre MLflow est un entier ; sinon modèle de démo ou de simulation.
function isRegistryVersion(version: string): boolean {
  return /^\d+$/.test(version)
}

export function ResultCard({ result }: { result: PredictResponse }) {
  const isPhishing = result.label === 'phishing'
  const percent = Math.round(result.proba_phishing * 100)
  const registry = isRegistryVersion(result.model_version)

  return (
    <section className={`result ${result.label}`} aria-live="polite">
      <div className="result-head">
        <span className="result-icon">
          <Icon name={isPhishing ? 'shieldAlert' : 'shieldCheck'} size={30} />
        </span>
        <div className="result-title">
          <p className="result-kicker">Verdict du modèle</p>
          <h2 className="verdict">{isPhishing ? 'Phishing' : 'Légitime'}</h2>
          <p className="advice">
            {isPhishing
              ? 'Ne saisissez pas vos identifiants sur ce site.'
              : 'Ce site semble sûr. Restez tout de même vigilant.'}
          </p>
        </div>
        <div className="result-score">
          <span className="percent">
            {percent}
            <small>%</small>
          </span>
          <span className="percent-label">probabilité de phishing</span>
        </div>
      </div>

      <p className="result-url" title={result.url}>
        <Icon name="link" size={16} />
        <code>{result.url}</code>
      </p>

      <div className="gauge-block">
        <div
          className="gauge"
          role="meter"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          aria-label="Probabilité de phishing"
        >
          <div className="gauge-fill" style={{ width: `${percent}%` }} />
          <div className="gauge-threshold" style={{ left: `${PHISHING_THRESHOLD * 100}%` }}>
            <span>seuil {PHISHING_THRESHOLD * 100} %</span>
          </div>
        </div>
        <div className="gauge-scale" aria-hidden="true">
          <span>0 %</span>
          <span>100 %</span>
        </div>
      </div>

      <Explanations explanations={result.explanations} label={result.label} />

      <footer className="result-foot">
        <p className="meta">
          <span className="chip-meta" title="Version du modèle qui a rendu ce verdict">
            <Icon name="layersStack" size={14} />
            {registry ? `Modèle v${result.model_version}` : `Modèle ${result.model_version}`}
          </span>
          {result.prediction_id !== null && (
            <span className="chip-meta">Prédiction n°&nbsp;{result.prediction_id}</span>
          )}
          {!registry && (
            <span
              className="demo-badge"
              title="Ce modèle ne vient pas du registre MLflow : le verdict sert uniquement à la démonstration."
            >
              Modèle de démonstration
            </span>
          )}
        </p>
        {/* Sans identifiant (API d'avant TICKET-74), rien à signaler. */}
        {result.prediction_id !== null && <FeedbackButton predictionId={result.prediction_id} />}
      </footer>
    </section>
  )
}
