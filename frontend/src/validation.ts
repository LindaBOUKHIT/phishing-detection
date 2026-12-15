// Vérifications faites avant d'appeler l'API, pour répondre tout de suite.
// L'API reste juge en dernier ressort (erreur 422, contrat C5).

export const MAX_URL_LENGTH = 2048

/** Renvoie un message d'erreur, ou null si l'URL peut être envoyée à l'API. */
export function validateUrl(raw: string): string | null {
  const url = raw.trim()
  if (!url) return 'Saisissez une URL.'
  if (url.length > MAX_URL_LENGTH) {
    return `L'URL est trop longue (${url.length} caractères, maximum ${MAX_URL_LENGTH}).`
  }
  if (/\s/.test(url)) return "Une URL ne contient pas d'espace."
  if (!/[.:]/.test(url)) return 'Cela ne ressemble pas à une URL (exemple : https://exemple.com).'
  return null
}
