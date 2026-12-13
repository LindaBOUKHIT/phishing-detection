import type { ReactNode } from 'react'
import type { IconName } from './components/Icon'

// Une icône par type d'indice (noms des features : contrat C2). Inconnue → icône générique.
const FEATURE_ICONS: Record<string, IconName> = {
  url_length: 'ruler',
  num_dots: 'dots',
  is_https: 'lock',
  num_subdomains: 'layers',
  tld_length: 'globe',
  tld_is_com: 'globe',
  tld_is_two_letters: 'globe',
  query_length: 'query',
  num_hyphens: 'minus',
  num_digits: 'hash',
  special_char_ratio: 'asterisk',
  url_entropy: 'shuffle',
  num_suspicious_words: 'key',
}

export function featureIcon(feature: string): IconName {
  return FEATURE_ICONS[feature] ?? 'search'
}

// Met en gras les nombres du message (« 4 mots », « 142 caractères », « 17 % »).
export function emphasizeNumbers(message: string): ReactNode[] {
  return message
    .split(/(\d+(?:[.,]\d+)?(?:\s?%)?)/)
    .filter((part) => part !== '')
    .map((part, index) => (/^\d/.test(part) ? <strong key={index}>{part}</strong> : part))
}
