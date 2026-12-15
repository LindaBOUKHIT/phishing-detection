import { useEffect, useState } from 'react'
import { Footer } from './components/Footer'
import { Header, type Page } from './components/Header'
import { AnalyzePage } from './pages/AnalyzePage'
import { HistoryPage } from './pages/HistoryPage'
import './App.css'

function pageFromHash(): Page {
  return window.location.hash === '#/historique' ? 'historique' : 'analyse'
}

function App() {
  const [page, setPage] = useState<Page>(pageFromHash)

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  return (
    <>
      <Header page={page} />
      <main className="app">
        {/* AnalyzePage reste montée pour garder le dernier résultat en changeant d'onglet. */}
        <div hidden={page !== 'analyse'}>
          <AnalyzePage />
        </div>
        {page === 'historique' && <HistoryPage />}
      </main>
      <Footer />
    </>
  )
}

export default App
