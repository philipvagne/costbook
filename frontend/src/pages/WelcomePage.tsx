import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, useNavigate } from 'react-router-dom'
import { useMe } from '../api/auth'
import { MAX_VENUE_NAME_LENGTH, useCreateVenue } from '../api/venues'
import ErrorMessage from '../components/ErrorMessage'
import styles from './Form.module.css'

// Shown to a person with no venue yet: one field, the name of their place.
export default function WelcomePage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { data: me } = useMe()
  const create = useCreateVenue()
  const [name, setName] = useState('')

  // Already has a venue (for example opened /welcome by hand): nothing to create here. While a
  // venue is being created, "me" is refreshed and would trigger this redirect early, so wait.
  if (me && me.venues.length > 0 && !create.isPending && !create.isSuccess) {
    return <Navigate to={`/v/${me.venues[0].id}`} replace />
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (create.isPending) return // never send the same venue twice
    create.mutate(name.trim(), { onSuccess: (venue) => navigate(`/v/${venue.id}`) })
  }

  return (
    <section>
      <h2>{t('welcome.title')}</h2>
      <p>{t('welcome.intro')}</p>
      <form onSubmit={onSubmit} className={styles.form}>
        <label htmlFor="venue-name">{t('welcome.nameLabel')}</label>
        <input
          id="venue-name"
          type="text"
          required
          maxLength={MAX_VENUE_NAME_LENGTH}
          placeholder={t('welcome.namePlaceholder')}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        {create.isError && <ErrorMessage error={create.error} />}
        <button type="submit" disabled={create.isPending || name.trim() === ''}>
          {create.isPending ? t('welcome.creating') : t('welcome.create')}
        </button>
      </form>
    </section>
  )
}
