import { useState } from 'react'
import { ApiError, sendFeedback } from '../api'
import { isReported, markReported } from '../reportedPredictions'
import { Icon } from './Icon'

type Status = 'idle' | 'sending' | 'sent' | 'error'

// TICKET-75 : « Le modèle s'est trompé » → POST /feedback { prediction_id, correct: false }.
// Une prédiction déjà signalée (ici ou sur l'autre page) affiche directement « Signalé ».
interface Props {
  predictionId: number
  // Variante compacte pour les lignes de l'historique.
  compact?: boolean
}

export function FeedbackButton({ predictionId, compact = false }: Props) {
  const [status, setStatus] = useState<Status>(() => (isReported(predictionId) ? 'sent' : 'idle'))
  const [error, setError] = useState<string | null>(null)

  async function handleClick() {
    setStatus('sending')
    setError(null)
    try {
      await sendFeedback(predictionId, false)
      markReported(predictionId)
      setStatus('sent')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erreur inattendue. Réessayez.')
      setStatus('error')
    }
  }

  if (status === 'sent') {
    return (
      <p className={compact ? 'feedback-sent compact' : 'feedback-sent'} role="status">
        <Icon name="check" size={16} />
        {compact ? 'Signalé' : 'Merci ! Votre signalement aidera à améliorer le modèle.'}
      </p>
    )
  }

  return (
    <div className={compact ? 'feedback compact' : 'feedback'}>
      <button
        type="button"
        className={compact ? 'ghost' : 'secondary'}
        onClick={handleClick}
        disabled={status === 'sending'}
        title={compact ? "Signaler que le modèle s'est trompé" : undefined}
      >
        <Icon name="flag" size={compact ? 14 : 16} />
        {status === 'sending' ? 'Envoi…' : compact ? 'Signaler' : "Le modèle s'est trompé"}
      </button>
      {error && (
        <p className="feedback-error" role="alert" title={compact ? error : undefined}>
          {error}
        </p>
      )}
    </div>
  )
}
