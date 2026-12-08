import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useVenue } from '../api/venues'
import LoadError from '../components/LoadError'

// The home page of one venue. Ingredients and products arrive in later milestones.
export default function VenuePage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams() // the :venueId part of the address
  const { data: venue, isPending, error, refetch } = useVenue(venueId)

  if (isPending) return <p role="status">{t('venue.loading')}</p>
  if (error) return <LoadError error={error} retry={() => refetch()} />

  return (
    <section>
      <h2>{venue.name}</h2>
      <p>{t('venue.hello')}</p>
      <p>
        <Link to={`/v/${venueId}/ingredients`}>{t('venue.ingredientsLink')}</Link>
      </p>
      <p>
        <Link to={`/v/${venueId}/invoices`}>{t('venue.invoicesLink')}</Link>
      </p>
      <p>
        <Link to={`/v/${venueId}/settings`}>{t('venue.settingsLink')}</Link>
      </p>
      <p>
        <Link to="/status">{t('status.title')}</Link>
      </p>
    </section>
  )
}
