import { emphasizeNumbers, featureIcon } from '../explanationFormat'
import type { Explanation, Label } from '../types'

interface Props {
  explanations: Explanation[]
  label: Label
}

// TICKET-73 : les 3 raisons du verdict renvoyées par l'API (contrat C5, TICKET-72).
// L'API les envoie de la plus à la moins importante.
export function Explanations({ explanations, label }: Props) {
  if (explanations.length === 0) return null

  return (
    <section className={`explanations ${label}`} aria-labelledby="why-title">
      <h3 id="why-title">
        Pourquoi&nbsp;? <span>les éléments qui ont le plus pesé</span>
      </h3>
      <ol>
        {explanations.slice(0, 3).map((explanation, index) => (
          <li key={explanation.feature} title={explanation.feature}>
            <span className="why-icon" aria-hidden="true">
              {featureIcon(explanation.feature)}
            </span>
            <span className="why-message">{emphasizeNumbers(explanation.message)}</span>
            <span className="why-rank" aria-label={`importance ${3 - index} sur 3`}>
              {[0, 1, 2].map((dot) => (
                <span key={dot} className={dot < 3 - index ? 'on' : undefined} />
              ))}
            </span>
          </li>
        ))}
      </ol>
    </section>
  )
}
