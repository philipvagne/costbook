import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { ApiError } from '../api/errors'
import ErrorMessage from './ErrorMessage'

// What a screen shows when loading its data failed. A broken address (the API answers 422
// "invalid_request" for an id that is not even an id) and someone else's venue (404) get the
// same friendly "not found" page. Anything else offers to try again.
export default function LoadError({ error, retry }: { error: unknown; retry: () => void }) {
  const { t } = useTranslation()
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
      <button type="button" onClick={retry}>
        {t('status.retry')}
      </button>
    </div>
  )
}
