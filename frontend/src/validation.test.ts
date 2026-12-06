import { describe, expect, it } from 'vitest'
import { MAX_URL_LENGTH, validateUrl } from './validation'

describe('validateUrl', () => {
  it.each([
    'https://fr.wikipedia.org/wiki/Hameçonnage',
    'http://paypa1-secure-login.com/verify',
    'http://192.168.0.1/login.php',
    'exemple.com',
    '  https://exemple.com  ', // les espaces autour sont ignorés
  ])('accepte %s', (url) => {
    expect(validateUrl(url)).toBeNull()
  })

  it('refuse une saisie vide ou faite d’espaces', () => {
    expect(validateUrl('')).toBe('Saisissez une URL.')
    expect(validateUrl('   ')).toBe('Saisissez une URL.')
  })

  it('refuse une URL trop longue en donnant sa longueur', () => {
    const url = 'https://exemple.com/' + 'a'.repeat(MAX_URL_LENGTH)
    expect(validateUrl(url)).toContain(`${url.length} caractères`)
  })

  it('accepte une URL de longueur maximale', () => {
    const url = 'https://exemple.com/'.padEnd(MAX_URL_LENGTH, 'a')
    expect(validateUrl(url)).toBeNull()
  })

  it('refuse une URL contenant un espace', () => {
    expect(validateUrl('https://exemple.com/mon compte')).toBe("Une URL ne contient pas d'espace.")
  })

  it('refuse un texte sans point ni deux-points', () => {
    expect(validateUrl('bonjour')).toMatch(/ne ressemble pas à une URL/)
  })
})
