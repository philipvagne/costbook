import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useVerifyLink } from '../api/auth'
import ErrorMessage from '../components/ErrorMessage'

// The page the emailed link opens: /login/verify?token=...
// The link only opens this page. The person must press "Sign in", because mail programs often
// open links by themselves to scan them, and that must not use up the link.
export default function VerifyPage() {
  const { t } = useTranslation()
  const location = useLocation()
  const navigate = useNavigate()
  const verify = useVerifyLink()

  // Read the token once, into state (memory). The address bar is cleaned right after, so the
  // token does not stay in the browser history or get copied by accident.
  const [token] = useState(() => new URLSearchParams(location.search).get('token'))
  useEffect(() => {
    navigate('/login/verify', { replace: true })
  }, [navigate])

  if (!token) {
    return (
      <section>
        <h2>{t('verify.title')}</h2>
        <p role="alert">{t('errors.invalid_login_link')}</p>
        <Link to="/login">{t('verify.askAgain')}</Link>
      </section>
    )
  }

  if (verify.isSuccess) {
    // Signed in: the router sends us on to the start page.
    return <NavigateHome />
  }

  return (
    <section>
      <h2>{t('verify.title')}</h2>
      <p>{t('verify.text')}</p>
      {verify.isError && (
        <>
          <ErrorMessage error={verify.error} />
          <p>
            <Link to="/login">{t('verify.askAgain')}</Link>
          </p>
        </>
      )}
      <button type="button" onClick={() => verify.mutate(token)} disabled={verify.isPending}>
        {verify.isPending ? t('verify.signingIn') : t('verify.signIn')}
      </button>
    </section>
  )
}

function NavigateHome() {
  const navigate = useNavigate()
  useEffect(() => {
    navigate('/', { replace: true })
  }, [navigate])
  return null
}
