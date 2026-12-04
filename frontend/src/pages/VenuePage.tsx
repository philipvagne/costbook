import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/errors'
import { useVenue } from '../api/venues'
import ErrorMessage from '../components/ErrorMessage'

// The home page of one venue. Ingredients and products arrive in later milestones.
export default function VenuePage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams() // the :venueId part of the address
  const { data: venue, isPending, error, refetch } = useVenue(venueId)

  if (isPending) return <p role="status">{t('venue.loading')}</p>
  if (error) {
    // A broken address (the API answers 422 "invalid_request" for an id that is not even an id)
    // gets the same friendly page as a venue that does not exist or is not yours.
    const code = error instanceof ApiError ? error.code : ''
    if (code === 'not_found' || code === 'invalid_request') {
      return (
        <div>
          <p role="alert">{t('errors.not_found')}</p>
          <Link to="/">{t('notFound.home')}</Link>
        </div>
      )
    }
    return (
      <div>
        <ErrorMessage error={error} />
        <button type="button" onClick={() => refetch()}>
          {t('status.retry')}
        </button>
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
