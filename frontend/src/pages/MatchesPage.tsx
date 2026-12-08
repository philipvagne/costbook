import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useForgetMatch, useMatches } from '../api/matches'
import ErrorMessage from '../components/ErrorMessage'
import styles from '../components/InvoiceReview.module.css'
import LoadError from '../components/LoadError'
import { useGuardedSend } from '../lib/useGuardedSend'

// What the app has learned from the invoices you saved: "this text means this". Forgetting a
// match only means the app stops suggesting it; no invoice and no price is touched.
export default function MatchesPage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  const list = useMatches(venueId)
  const forget = useForgetMatch(venueId)
  const { busy, send } = useGuardedSend()
  const [forgotten, setForgotten] = useState('')

  if (list.error) return <LoadError error={list.error} retry={() => void list.refetch()} />
  if (!list.data) return <p role="status">{t('matches.loading')}</p>

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}/invoices`}>{t('invoices.back')}</Link>
      </p>
      <h2>{t('matches.title')}</h2>
      <p>{t('matches.intro')}</p>
      {forgotten && <p role="status">{t('matches.forgotten', { text: forgotten })}</p>}
      {forget.isError && <ErrorMessage error={forget.error} />}
      {list.data.length === 0 ? (
        <p>{t('matches.empty')}</p>
      ) : (
        <ul className={styles.plainList}>
          {list.data.map((match) => (
            <li key={match.id} className={styles.item}>
              <strong>{match.text}</strong>
              <span>{t(`invoices.kind.${match.kind}`)}</span>
              {match.ingredient && (
                <span>
                  {match.ingredient.name}
                  {match.ingredient.archived ? ` (${t('matches.archived')})` : ''}
                </span>
              )}
              <button
                type="button"
                disabled={busy}
                aria-label={t('matches.forgetLabel', { text: match.text })}
                onClick={() => {
                  setForgotten('')
                  void send(
                    () => forget.mutateAsync(match.id),
                    () => setForgotten(match.text),
                  )
                }}
              >
                {t('matches.forget')}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
