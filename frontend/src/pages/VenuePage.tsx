import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useVenue } from '../api/venues'
import ErrorMessage from '../components/ErrorMessage'

// The home page of one venue. Ingredients and products arrive in later milestones.
export default function VenuePage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams() // the :venueId part of the address
  const { data: venue, isPending, error, refetch } = useVenue(venueId)

  if (isPending) return <p role="status">{t('venue.loading')}</p>
  if (error) {
    const notFound = (error as { code?: string }).code === 'not_found'
    return (
      <div>
        <ErrorMessage error={error} />
        {notFound ? (
          <Link to="/">{t('notFound.home')}</Link>
        ) : (
          <button type="button" onClick={() => refetch()}>
            {t('status.retry')}
          </button>
        )}
      </div>
    )
  }

  return (
    <section>
      <h2>{venue.name}</h2>
      <p>{t('venue.hello')}</p>
      <p>
        <Link to="/status">{t('status.title')}</Link>
      </p>
    </section>
  )
}
