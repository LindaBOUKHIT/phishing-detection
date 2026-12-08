import { useState, type FormEvent } from 'react'
import { predict } from './api'
import type { PredictResponse } from './types'
import './App.css'

function App() {
  const [url, setUrl] = useState('')
  const [result, setResult] = useState<PredictResponse | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = url.trim()
    if (!trimmed) return
    setResult(await predict(trimmed))
  }

  return (
    <main className="app">
      <h1>Cette URL est-elle du phishing ?</h1>

      <form className="url-form" onSubmit={handleSubmit}>
        <label htmlFor="url-input" className="visually-hidden">
          URL à analyser
        </label>
        <input
          id="url-input"
          type="text"
          placeholder="http://exemple.com/connexion"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
        />
        <button type="submit" disabled={!url.trim()}>
          Analyser
        </button>
      </form>

      {result && <Result result={result} />}
    </main>
  )
}

function Result({ result }: { result: PredictResponse }) {
  const isPhishing = result.label === 'phishing'
  return (
    <section className={`result ${result.label}`} aria-live="polite">
      <p className="verdict">{isPhishing ? 'Phishing' : 'Légitime'}</p>
      <p className="proba">
        {Math.round(result.proba_phishing * 100)} % de probabilité de phishing
      </p>
      <p className="meta">
        {result.url} · modèle v{result.model_version}
      </p>
    </section>
  )
}

export default App
