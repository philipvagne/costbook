import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { PriceRow, useDeletePrice } from '../api/ingredients'
import { priceSentence, typedSentence } from '../lib/priceText'
import { useGuardedSend } from '../lib/useGuardedSend'
import ErrorMessage from './ErrorMessage'
import styles from './PriceHistory.module.css'

type Props = {
  prices: PriceRow[] // newest first, as the API sends them
  currentId: string | null // which one counts now (decided by the API)
  remove: ReturnType<typeof useDeletePrice> // the page owns the request; this only asks and shows
}

// The price history. Deleting a price takes two steps, in the page (no browser pop-up): "Ta bort"
// turns that row into a question, "Ja, ta bort" does it.
export default function PriceHistory({ prices, currentId, remove }: Props) {
  const { t, i18n } = useTranslation()
  const [asking, setAsking] = useState<string | null>(null) // the row that shows the question
  const [deleted, setDeleted] = useState(false)
  const { busy, send } = useGuardedSend()
  const cameFrom = useRef<string | null>(null) // where the cursor goes back to after "Avbryt"

  // After "Avbryt" (or Esc) the cursor returns to the row's "Ta bort" button.
  useEffect(() => {
    if (asking === null && cameFrom.current) {
      document.getElementById(`delete-${cameFrom.current}`)?.focus()
      cameFrom.current = null
    }
  }, [asking])

  function ask(id: string) {
    if (busy) return
    cameFrom.current = id
    setDeleted(false)
    remove.reset()
    setAsking(id)
  }

  function confirm(id: string) {
    void send(
      () => remove.mutateAsync(id),
      () => {
        cameFrom.current = null // the row is gone: the cursor goes to the heading instead
        setAsking(null)
        setDeleted(true)
        document.getElementById('history-heading')?.focus()
      },
    )
  }

  if (prices.length === 0) {
    return (
      <>
        {deleted && <p role="status">{t('ingredients.deleted')}</p>}
        <p>{t('ingredients.noHistory')}</p>
      </>
    )
  }

  return (
    <>
      {deleted && <p role="status">{t('ingredients.deleted')}</p>}
      <ul className={styles.list}>
        {prices.map((row) => {
          const typed = typedSentence(row, t, i18n.language)
          const words = { date: row.effective_on, typed }
          return (
            <li
              key={row.id}
              className={styles.row}
              onKeyDown={(event) => {
                if (event.key === 'Escape' && asking === row.id && !busy) setAsking(null)
              }}
            >
              <span className={styles.date}>{row.effective_on}</span>
              <span className={styles.typed}>{typed}</span>
              <span className={styles.cost}>{priceSentence(row.shown, t, i18n.language)}</span>
              {row.source === 'invoice' && (
                <span className={styles.tag}>{t('ingredients.fromInvoice')}</span>
              )}
              {row.id === currentId && (
                <strong className={styles.tag}>{t('ingredients.currentTag')}</strong>
              )}
              {asking === row.id ? (
                <span
                  role="group"
                  aria-label={t('ingredients.deleteAsk', words)}
                  className={styles.ask}
                >
                  <span>{t('ingredients.deleteAsk', words)}</span>
                  <button type="button" disabled={busy} onClick={() => confirm(row.id)}>
                    {busy ? t('ingredients.deleting') : t('ingredients.deleteYes')}
                  </button>
                  <button type="button" autoFocus disabled={busy} onClick={() => setAsking(null)}>
                    {t('ingredients.cancel')}
                  </button>
                </span>
              ) : (
                <button
                  type="button"
                  id={`delete-${row.id}`}
                  aria-label={t('ingredients.deleteLabel', words)}
                  onClick={() => ask(row.id)}
                >
                  {t('ingredients.deleteButton')}
                </button>
              )}
            </li>
          )
        })}
      </ul>
      {remove.isError && <ErrorMessage error={remove.error} />}
    </>
  )
}
