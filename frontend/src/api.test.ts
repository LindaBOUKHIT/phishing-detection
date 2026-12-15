import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_URL, ApiError, getHealth, getHistory, predict, sendFeedback } from './api'

// Remplace fetch par une fausse API qui renvoie `body` avec le code `status`.
function mockFetch(status: number, body: unknown = {}) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function errorKind(promise: Promise<unknown>) {
  const error = await promise.catch((e: unknown) => e)
  expect(error).toBeInstanceOf(ApiError)
  return (error as ApiError).kind
}

const C5_RESPONSE = {
  prediction_id: 42,
  url: 'http://paypa1-secure-login.com/verify',
  label: 'phishing',
  proba_phishing: 0.93,
  model_version: '3',
  explanations: [{ feature: 'num_dots', message: 'Beaucoup de points dans le domaine' }],
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('predict', () => {
  it('envoie l’URL en POST /predict et renvoie la réponse au format C5', async () => {
    const fetchMock = mockFetch(200, C5_RESPONSE)

    const result = await predict(C5_RESPONSE.url)

    expect(result).toEqual(C5_RESPONSE)
    const [address, init] = fetchMock.mock.calls[0]
    expect(address).toBe(`${API_URL}/predict`)
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ url: C5_RESPONSE.url })
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
  })

  it('accepte l’ancien format de TICKET-45 (proba, sans prediction_id ni explications)', async () => {
    mockFetch(200, { label: 'legitimate', proba: 0.12, model_version: 1 })

    const result = await predict('https://fr.wikipedia.org')

    expect(result).toEqual({
      prediction_id: null,
      url: 'https://fr.wikipedia.org',
      label: 'legitimate',
      proba_phishing: 0.12,
      model_version: '1',
      explanations: [],
    })
  })

  it.each([
    [422, 'invalid_url'],
    [503, 'model_unavailable'],
    [500, 'server'],
  ])('traduit le code HTTP %i en erreur « %s »', async (status, kind) => {
    mockFetch(status, { detail: 'erreur' })
    expect(await errorKind(predict('https://exemple.com'))).toBe(kind)
  })

  it('signale une API injoignable quand fetch échoue', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    expect(await errorKind(predict('https://exemple.com'))).toBe('unreachable')
  })

  it.each([
    ['un label inconnu', { label: 'suspect', proba_phishing: 0.5 }],
    ['une probabilité absente', { label: 'phishing' }],
  ])('refuse une réponse avec %s', async (_cas, body) => {
    mockFetch(200, body)
    expect(await errorKind(predict('https://exemple.com'))).toBe('server')
  })
})

describe('getHistory', () => {
  it('appelle GET /history?limit=20 par défaut et garde created_at', async () => {
    const fetchMock = mockFetch(200, [{ ...C5_RESPONSE, created_at: '2026-12-06T10:00:00Z' }])

    const items = await getHistory()

    expect(fetchMock.mock.calls[0][0]).toBe(`${API_URL}/history?limit=20`)
    expect(fetchMock.mock.calls[0][1].headers).toBeUndefined() // GET sans corps
    expect(items).toEqual([{ ...C5_RESPONSE, created_at: '2026-12-06T10:00:00Z' }])
  })

  it('refuse une réponse qui n’est pas une liste', async () => {
    mockFetch(200, { items: [] })
    expect(await errorKind(getHistory())).toBe('server')
  })
})

describe('sendFeedback', () => {
  it('envoie prediction_id et correct en POST /feedback', async () => {
    const fetchMock = mockFetch(201, {})

    await sendFeedback(42, false)

    const [address, init] = fetchMock.mock.calls[0]
    expect(address).toBe(`${API_URL}/feedback`)
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ prediction_id: 42, correct: false })
  })

  it('distingue une base de données indisponible d’un modèle absent', async () => {
    mockFetch(503, { detail: 'Base de données indisponible' })
    expect(await errorKind(sendFeedback(42, false))).toBe('database_unavailable')
  })
})

describe('getHealth', () => {
  it('lit le statut et la version du modèle servie', async () => {
    const fetchMock = mockFetch(200, { status: 'ok', model_version: 3 })

    expect(await getHealth()).toEqual({ ok: true, modelVersion: '3' })
    expect(fetchMock.mock.calls[0][0]).toBe(`${API_URL}/health`)
  })

  it('signale une API sans modèle chargé', async () => {
    mockFetch(200, { status: 'degraded', model_version: null })

    expect(await getHealth()).toEqual({ ok: false, modelVersion: null })
  })

  it('lève une ApiError si l’API est injoignable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    expect(await errorKind(getHealth())).toBe('unreachable')
  })

  it('distingue un 503 « Modèle indisponible » d’une API injoignable', async () => {
    mockFetch(503, { detail: 'Modèle indisponible' })

    expect(await errorKind(getHealth())).toBe('model_unavailable')
  })

  it('suppose le modèle absent quand un 503 n’a pas de corps lisible', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('oops', { status: 503 })))

    expect(await errorKind(getHealth())).toBe('model_unavailable')
  })
})
