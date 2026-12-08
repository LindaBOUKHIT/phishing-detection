import type { ReactNode } from 'react'

// Une icône par type d'indice (noms des features : contrat C2). Inconnue → icône générique.
const FEATURE_ICONS: Record<string, string> = {
  url_length: '📏',
  num_dots: '⋯',
  is_https: '🔒',
  num_subdomains: '🧩',
  tld_length: '🌐',
  tld_is_com: '🌐',
  tld_is_two_letters: '🌐',
  query_length: '❓',
  num_hyphens: '➖',
  num_digits: '🔢',
  special_char_ratio: '✳',
  url_entropy: '🎲',
  num_suspicious_words: '🔑',
}

export function featureIcon(feature: string): string {
  return FEATURE_ICONS[feature] ?? '🔎'
}

// Met en gras les nombres du message (« 4 mots », « 142 caractères », « 17 % »).
export function emphasizeNumbers(message: string): ReactNode[] {
  return message
    .split(/(\d+(?:[.,]\d+)?(?:\s?%)?)/)
    .filter((part) => part !== '')
    .map((part, index) => (/^\d/.test(part) ? <strong key={index}>{part}</strong> : part))
}
