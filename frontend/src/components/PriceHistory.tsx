import { useTranslation } from 'react-i18next'
import type { PriceRow } from '../api/ingredients'
import { priceSentence, typedSentence } from '../lib/priceText'
import styles from './PriceHistory.module.css'

type Props = {
  prices: PriceRow[] // newest first, as the API sends them
  currentId: string | null // which one counts now (decided by the API)
}

// The price history, only showing what it is given.
export default function PriceHistory({ prices, currentId }: Props) {
  const { t, i18n } = useTranslation()
  if (prices.length === 0) return <p>{t('ingredients.noHistory')}</p>
  return (
    <ul className={styles.list}>
      {prices.map((row) => (
        <li key={row.id} className={styles.row}>
          <span className={styles.date}>{row.effective_on}</span>
          <span className={styles.typed}>{typedSentence(row, t, i18n.language)}</span>
          <span className={styles.cost}>{priceSentence(row.shown, t, i18n.language)}</span>
          {row.id === currentId && (
            <strong className={styles.tag}>{t('ingredients.currentTag')}</strong>
          )}
        </li>
      ))}
    </ul>
  )
}
