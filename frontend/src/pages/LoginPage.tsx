import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, useSearchParams } from 'react-router-dom'
import { useMe, useRequestLink } from '../api/auth'
import ErrorMessage from '../components/ErrorMessage'
import styles from './Form.module.css'

// The API sends the browser back to /login?error=<one of these> when Google sign-in fails.
// Only these known values are ever turned into text.
const GOOGLE_ERRORS = ['google_failed', 'google_not_available']

export default function LoginPage() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const request = useRequestLink()
  const [email, setEmail] = useState('')
  const [params] = useSearchParams()
  const errorFromAddress = params.get('error')
  const googleError = GOOGLE_ERRORS.includes(errorFromAddress ?? '') ? errorFromAddress : null

  if (me) return <Navigate to="/" replace />

  function onSubmit(event: FormEvent) {
    event.preventDefault() // stop the browser from reloading the page
    request.mutate(email)
  }

  if (request.isSuccess) {
    return (
      <section>
        <h2>{t('login.sentTitle')}</h2>
        <p role="status">{t('login.sentText', { email })}</p>
        <button type="button" onClick={() => request.reset()}>
          {t('login.useOtherEmail')}
        </button>
      </section>
    )
  }

  return (
    <section>
      <h2>{t('login.title')}</h2>
      {googleError && (
        <p role="alert" className={styles.error}>
          {t(`errors.${googleError}`)}
        </p>
      )}
      {/* A plain link, not a router link: Google sign-in is a full page trip to Google and back. */}
      <a href="/api/auth/google/login" className={styles.googleButton}>
        {t('login.google')}
      </a>
      <p>{t('login.or')}</p>
      <p>{t('login.intro')}</p>
      <form onSubmit={onSubmit} className={styles.form}>
        <label htmlFor="email">{t('login.emailLabel')}</label>
        <input
          id="email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        {request.isError && <ErrorMessage error={request.error} />}
        <button type="submit" disabled={request.isPending}>
          {request.isPending ? t('login.sending') : t('login.send')}
        </button>
      </form>
    </section>
  )
}
