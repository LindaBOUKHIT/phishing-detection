import type { Label, PredictResponse } from './types'

// Adresse de l'API : variable d'environnement VITE_API_URL (voir .env.example).
export const API_URL: string = (
  import.meta.env.VITE_API_URL ?? 'http://localhost:8000'
).replace(/\/+$/, '')

const TIMEOUT_MS = 10_000

export type ApiErrorKind = 'invalid_url' | 'model_unavailable' | 'unreachable' | 'server'

export class ApiError extends Error {
  readonly kind: ApiErrorKind

  constructor(kind: ApiErrorKind, message: string) {
    super(message)
    this.kind = kind
  }
}

/** Appelle `POST /predict` (contrat C5). Lève une ApiError lisible en cas d'échec. */
export async function predict(url: string): Promise<PredictResponse> {
  let response: Response
  try {
    response = await fetch(`${API_URL}/predict`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
  } catch {
    throw new ApiError(
      'unreachable',
      "L'API ne répond pas. Vérifiez qu'elle est lancée, puis réessayez.",
    )
  }

  if (response.ok) {
    return toPredictResponse(await response.json(), url)
  }
  if (response.status === 422) {
    throw new ApiError(
      'invalid_url',
      "Cette URL n'est pas valide. Vérifiez-la (exemple : https://exemple.com).",
    )
  }
  if (response.status === 503) {
    throw new ApiError(
      'model_unavailable',
      "Le modèle n'est pas encore disponible. Réessayez dans un instant.",
    )
  }
  throw new ApiError('server', `Erreur de l'API (code ${response.status}). Réessayez.`)
}

// Accepte aussi l'ancien format de TICKET-45 (`proba` au lieu de `proba_phishing`,
// sans `prediction_id` ni `explanations`), le temps que l'API passe au contrat C5.
function toPredictResponse(data: Record<string, unknown>, url: string): PredictResponse {
  const proba = Number(data.proba_phishing ?? data.proba)
  const label = data.label
  if ((label !== 'phishing' && label !== 'legitimate') || Number.isNaN(proba)) {
    throw new ApiError('server', "Réponse de l'API inattendue.")
  }
  return {
    prediction_id: typeof data.prediction_id === 'number' ? data.prediction_id : null,
    url: typeof data.url === 'string' ? data.url : url,
    label: label as Label,
    proba_phishing: proba,
    model_version: String(data.model_version ?? '?'),
    explanations: Array.isArray(data.explanations) ? data.explanations : [],
  }
}
