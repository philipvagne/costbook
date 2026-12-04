import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { useMe } from '../api/auth'

// Placeholder start page for M1. Venues, ingredients and products arrive in later milestones.
export default function HomePage() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  if (!me) return null // RequireAuth guarantees a signed-in user, this only helps TypeScript

  return (
    <section>
      <h2>{t('home.welcome')}</h2>
      {me.venues.length === 0 ? (
        <p>{t('home.noVenues')}</p>
      ) : (
        <ul>
          {me.venues.map((venue) => (
            <li key={venue.id}>{venue.name}</li>
          ))}
        </ul>
      )}
      <p>
        <Link to="/status">{t('status.title')}</Link>
      </p>
    </section>
  )
}
