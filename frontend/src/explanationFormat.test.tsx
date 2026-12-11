import { isValidElement } from 'react'
import { describe, expect, it } from 'vitest'
import { emphasizeNumbers, featureIcon } from './explanationFormat'

describe('featureIcon', () => {
  it('donne une icône propre à chaque type connu', () => {
    expect(featureIcon('is_https')).toBe('lock')
    expect(featureIcon('num_suspicious_words')).toBe('key')
  })

  it('retombe sur une icône générique pour une feature inconnue', () => {
    expect(featureIcon('nouvelle_feature')).toBe('search')
  })
})

describe('emphasizeNumbers', () => {
  const bold = (parts: ReturnType<typeof emphasizeNumbers>) =>
    parts.filter(isValidElement).map((part) => (part.props as { children: string }).children)

  it('met les nombres en gras et garde le texte autour', () => {
    const parts = emphasizeNumbers("L'URL est longue (142 caractères)")
    expect(bold(parts)).toEqual(['142'])
    expect(parts[0]).toBe("L'URL est longue (")
  })

  it('garde le signe pourcentage avec son nombre', () => {
    expect(bold(emphasizeNumbers('17 % de caractères spéciaux et 3.5 points'))).toEqual([
      '17 %',
      '3.5',
    ])
  })

  it('laisse un message sans nombre intact', () => {
    expect(emphasizeNumbers("L'URL n'utilise pas HTTPS")).toEqual(["L'URL n'utilise pas HTTPS"])
  })
})
