import { useState } from 'react'
import { ApiError, sendFeedback } from '../api'

type Status = 'idle' | 'sending' | 'sent' | 'error'

// TICKET-75 : « Le modèle s'est trompé » → POST /feedback { prediction_id, correct: false }.
export function FeedbackButton({ predictionId }: { predictionId: number }) {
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

  if (status === 'sent') {
    return (
      <p className="feedback-sent" role="status">
        ✓ Merci&nbsp;! Votre signalement aidera à améliorer le modèle.
      </p>
    )
  }

  return (
    <div className="feedback">
      <button
        type="button"
        className="secondary"
        onClick={handleClick}
        disabled={status === 'sending'}
      >
        {status === 'sending' ? 'Envoi…' : "Le modèle s'est trompé"}
      </button>
      {error && (
        <p className="feedback-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
