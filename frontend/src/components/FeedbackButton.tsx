import { useState } from 'react'
import { ApiError, sendFeedback } from '../api'

type Status = 'idle' | 'sending' | 'sent' | 'error'

// TICKET-75 : « Le modèle s'est trompé » → POST /feedback { prediction_id, correct: false }.
interface Props {
  predictionId: number
  // Variante compacte pour les lignes de l'historique.
  compact?: boolean
}

export function FeedbackButton({ predictionId, compact = false }: Props) {
  const [status, setStatus] = useState<Status>('idle')
  const [error, setError] = useState<string | null>(null)

  async function handleClick() {
    setStatus('sending')
    setError(null)
    try {
      await sendFeedback(predictionId, false)
      setStatus('sent')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erreur inattendue. Réessayez.')
      setStatus('error')
    }
  }

  if (status === 'sent' && compact) {
    return (
      <span className="feedback-sent compact" role="status">
        ✓ Signalé
      </span>
    )
  }

  if (status === 'sent') {
    return (
      <p className="feedback-sent" role="status">
        ✓ Merci&nbsp;! Votre signalement aidera à améliorer le modèle.
      </p>
    )
  }

  return (
    <div className={compact ? 'feedback compact' : 'feedback'}>
      <button
        type="button"
        className="secondary"
        onClick={handleClick}
        disabled={status === 'sending'}
        title={compact ? "Signaler que le modèle s'est trompé" : undefined}
      >
        {status === 'sending' ? 'Envoi…' : compact ? 'Signaler une erreur' : "Le modèle s'est trompé"}
      </button>
      {error && (
        <p className="feedback-error" role="alert" title={compact ? error : undefined}>
          {error}
        </p>
      )}
    </div>
  )
}
