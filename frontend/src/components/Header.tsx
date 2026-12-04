export type Page = 'analyse' | 'historique'

interface Props {
  page: Page
}

// Onglets en liens « #/… » : le bouton Retour du navigateur fonctionne sans routeur.
export function Header({ page }: Props) {
  return (
    <header className="header">
      <div className="header-inner">
        <span className="logo" aria-hidden="true">
          ✓
        </span>
        <span className="brand">Phishing Detection</span>
        <nav className="tabs" aria-label="Pages">
          <a href="#/" aria-current={page === 'analyse' ? 'page' : undefined}>
            Analyser
          </a>
          <a href="#/historique" aria-current={page === 'historique' ? 'page' : undefined}>
            Historique
          </a>
        </nav>
      </div>
    </header>
  )
}
