import type { HistoryItem, Label, PredictResponse } from './types'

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

/** Envoie une requête à l'API ; lève une ApiError lisible si elle échoue. */
async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
  } catch {
    throw new ApiError(
      'unreachable',
      "L'API ne répond pas. Vérifiez qu'elle est lancée, puis réessayez.",
    )
  }
  if (response.ok) return response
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

export interface Health {
  ok: boolean
  modelVersion: string | null
}

/** `GET /health` : l'API répond-elle, et quel modèle sert-elle ? */
export async function getHealth(): Promise<Health> {
  const response = await request('/health')
  const data = (await response.json()) as Record<string, unknown>
  const version = data.model_version
  return {
    ok: data.status === 'ok',
    modelVersion: version === null || version === undefined ? null : String(version),
  }
}

/** `POST /predict` (contrat C5). */
export async function predict(url: string): Promise<PredictResponse> {
  const response = await request('/predict', {
    method: 'POST',
    body: JSON.stringify({ url }),
  })
  return toPredictResponse(await response.json(), url)
}

/** `GET /history?limit=N` (contrat C5, TICKET-74) : les dernières prédictions. */
export async function getHistory(limit = 20): Promise<HistoryItem[]> {
  const response = await request(`/history?limit=${limit}`)
  const data: unknown = await response.json()
  if (!Array.isArray(data)) {
    throw new ApiError('server', "Réponse de l'API inattendue.")
  }
  return data.map((item: Record<string, unknown>) => ({
    ...toPredictResponse(item, ''),
    created_at: String(item.created_at ?? ''),
  }))
}

/** `POST /feedback` (contrat C5, TICKET-74) : signale si la prédiction était juste. */
export async function sendFeedback(predictionId: number, correct: boolean): Promise<void> {
  await request('/feedback', {
    method: 'POST',
    body: JSON.stringify({ prediction_id: predictionId, correct }),
  })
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
