import { ApiStatus } from './ApiStatus'
import { Icon } from './Icon'

export type Page = 'analyse' | 'historique'

interface Props {
  page: Page
}

// Onglets en liens « #/… » : le bouton Retour du navigateur fonctionne sans routeur.
export function Header({ page }: Props) {
  return (
    <header className="header">
      <div className="header-inner">
        <a className="brand" href="#/" aria-label="Phishing Detection, accueil">
          <span className="logo">
            <Icon name="shieldCheck" size={20} />
          </span>
          <span className="brand-name">
            Phishing<span>Detection</span>
          </span>
        </a>
        <nav className="tabs" aria-label="Pages">
          <a href="#/" aria-current={page === 'analyse' ? 'page' : undefined}>
            <Icon name="search" size={16} />
            Analyser
          </a>
          <a href="#/historique" aria-current={page === 'historique' ? 'page' : undefined}>
            <Icon name="layersStack" size={16} />
            Historique
          </a>
        </nav>
        <ApiStatus />
      </div>
    </header>
  )
}
