import type { FormEvent } from 'react'

const EXAMPLES = ['https://www.google.com', 'http://192.168.0.1/login.php', 'https://amazon-verif.xyz/account']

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
