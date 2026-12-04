import { useTranslation } from 'react-i18next'
import { Navigate, Outlet } from 'react-router-dom'
import { useMe } from '../api/auth'
import ErrorMessage from './ErrorMessage'

// A "layout route": it wraps every page that needs a signed-in user. <Outlet /> is where the
// wrapped page appears. Signed out -> go to /login.
export default function RequireAuth() {
  const { t } = useTranslation()
  const { data, isPending, error, refetch } = useMe()

  if (isPending) return <p role="status">{t('auth.loading')}</p>
  if (error) {
    return (
      <div>
        <ErrorMessage error={error} />
        <button type="button" onClick={() => refetch()}>
          {t('status.retry')}
        </button>
      </div>
    )
  }
  if (data === null) return <Navigate to="/login" replace />
  return <Outlet />
}
