import { useState, useSyncExternalStore } from 'react'
import { ApiError, sendFeedback } from '../api'
import { isReported, markReported, subscribeReported } from '../reportedPredictions'
import { Icon } from './Icon'

type Status = 'idle' | 'sending' | 'error'

// TICKET-75 : « Le modèle s'est trompé » → POST /feedback { prediction_id, correct: false }.
// L'état « signalé » vient du store partagé : une prédiction signalée ici ou sur l'autre
// page (même restée montée) affiche « Signalé » partout et n'est jamais renvoyée.
interface Props {
  predictionId: number
  // Variante compacte pour les lignes de l'historique.
  compact?: boolean
}

export function FeedbackButton({ predictionId, compact = false }: Props) {
  const reported = useSyncExternalStore(subscribeReported, () => isReported(predictionId))
  const [status, setStatus] = useState<Status>('idle')
  const [error, setError] = useState<string | null>(null)

  async function handleClick() {
    if (isReported(predictionId)) return // déjà signalée entre-temps (autre page)
    setStatus('sending')
    setError(null)
    try {
      await sendFeedback(predictionId, false)
      markReported(predictionId)
      setStatus('idle')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erreur inattendue. Réessayez.')
      setStatus('error')
    }
  }

  if (reported) {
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
