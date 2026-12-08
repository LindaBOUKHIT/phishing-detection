// Format de réponse de l'API, contrat C5 (docs/contrats.md).

export type Label = 'phishing' | 'legitimate'

export interface Explanation {
  feature: string
  message: string
}

export interface PredictResponse {
  prediction_id: number | null // null tant que l'API n'enregistre pas en base
  url: string
  label: Label
  proba_phishing: number
  model_version: string
  explanations: Explanation[]
}
