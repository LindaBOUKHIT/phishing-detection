import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  isReported,
  markReported,
  resetReportedCache,
  subscribeReported,
} from './reportedPredictions'

const KEY = 'phishing-detection:reported-predictions'

// localStorage minimal : l'environnement de test (node) n'a pas de DOM.
function fakeStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial))
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    data,
  }
}

beforeEach(() => resetReportedCache())
afterEach(() => vi.unstubAllGlobals())

describe('reportedPredictions', () => {
  it('retient une prédiction signalée et la persiste', () => {
    const storage = fakeStorage()
    vi.stubGlobal('window', { localStorage: storage })

    expect(isReported(42)).toBe(false)
    markReported(42)

    expect(isReported(42)).toBe(true)
    expect(isReported(43)).toBe(false)
    expect(JSON.parse(storage.data.get(KEY)!)).toEqual([42])
  })

  it('reprend les signalements d’une visite précédente (autre page, rechargement)', () => {
    vi.stubGlobal('window', { localStorage: fakeStorage({ [KEY]: '[7, 42]' }) })

    expect(isReported(42)).toBe(true)
    expect(isReported(7)).toBe(true)
  })

  it('ignore un contenu illisible', () => {
    vi.stubGlobal('window', { localStorage: fakeStorage({ [KEY]: '{pas du json' }) })

    expect(isReported(42)).toBe(false)
  })

  it('garde le signalement en mémoire si le localStorage est refusé', () => {
    vi.stubGlobal('window', {
      localStorage: {
        getItem: () => {
          throw new Error('SecurityError')
        },
        setItem: () => {
          throw new Error('SecurityError')
        },
      },
    })

    markReported(42)

    expect(isReported(42)).toBe(true)
  })

  it('prévient les abonnés d’un nouveau signalement, une seule fois par prédiction', () => {
    vi.stubGlobal('window', { localStorage: fakeStorage() })
    const listener = vi.fn()
    const unsubscribe = subscribeReported(listener)

    markReported(42)
    markReported(42)
    expect(listener).toHaveBeenCalledTimes(1)

    unsubscribe()
    markReported(43)
    expect(listener).toHaveBeenCalledTimes(1)
  })
})
