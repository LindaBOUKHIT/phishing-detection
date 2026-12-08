import type { PredictResponse } from './types'

// TICKET-49 : réponse écrite en dur au format C5, pour avancer sans l'API.
// TICKET-50 remplacera le corps de cette fonction par un vrai `POST /predict`.
export async function predict(url: string): Promise<PredictResponse> {
  await new Promise((resolve) => setTimeout(resolve, 400))
  return {
    prediction_id: 42,
    url,
    label: 'phishing',
    proba_phishing: 0.93,
    model_version: '1',
    explanations: [],
  }
}
