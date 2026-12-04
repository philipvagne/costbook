import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import styles from './ErrorMessage.module.css'

// Turns an error into a plain-language sentence. Unknown codes get a general message.
export default function ErrorMessage({ error }: { error: unknown }) {
  const { t } = useTranslation()
  const code = error instanceof ApiError ? error.code : 'unknown'
  return (
    <p role="alert" className={styles.error}>
      {t(`errors.${code}`, { defaultValue: t('errors.unknown') })}
    </p>
  )
}
