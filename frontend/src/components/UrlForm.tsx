import type { FormEvent } from 'react'

// Les 3 URLs du script de démo (docs/demo.md) : légitime, phishing évident, piégeuse.
const EXAMPLES = [
  'https://fr.wikipedia.org/wiki/Hameçonnage',
  'http://paypa1-secure-login.com/verify',
  'https://www.paypal.com.secure-account-update.info/login',
]

interface Props {
  url: string
  onChange: (url: string) => void
  onSubmit: () => void
  loading: boolean
  validationError: string | null
}

export function UrlForm({ url, onChange, onSubmit, loading, validationError }: Props) {
  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSubmit()
  }

  return (
    <form className="url-form" onSubmit={handleSubmit} noValidate>
      <label htmlFor="url-input" className="visually-hidden">
        URL à analyser
      </label>
      <div className="url-row">
        <input
          id="url-input"
          type="text"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          placeholder="Collez une URL, ex. http://exemple.com/connexion"
          value={url}
          onChange={(event) => onChange(event.target.value)}
          aria-invalid={validationError !== null}
          aria-describedby={validationError ? 'url-error' : undefined}
          className={validationError ? 'invalid' : undefined}
        />
        <button type="submit" disabled={loading}>
          {loading && <span className="spinner" aria-hidden="true" />}
          {loading ? 'Analyse…' : 'Analyser'}
        </button>
      </div>
      {validationError && (
        <p id="url-error" className="field-error">
          {validationError}
        </p>
      )}
      <p className="examples">
        Exemples :{' '}
        {EXAMPLES.map((example) => (
          <button
            key={example}
            type="button"
            className="example"
            onClick={() => onChange(example)}
            disabled={loading}
          >
            {example}
          </button>
        ))}
      </p>
    </form>
  )
}
