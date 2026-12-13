import { API_URL } from '../api'

export function Footer() {
  return (
    <footer className="footer">
      <div className="footer-inner">
        <span>
          <strong>Phishing Detection</strong> · projet MLOps · données PhiUSIIL (UCI #967)
        </span>
        <nav aria-label="Liens techniques">
          <a href={`${API_URL}/docs`} target="_blank" rel="noreferrer">
            Documentation de l'API
          </a>
        </nav>
      </div>
    </footer>
  )
}
