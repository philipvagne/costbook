import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { fetchHealth } from '../api/health'
import styles from './StatusPage.module.css'

export default function StatusPage() {
  const { t } = useTranslation()

  // useQuery (from TanStack Query) fetches data for us and tells us which state we are in:
  // still loading, failed, or done. It also caches the result and can retry.
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
  })

  return (
    <section>
      <h2>{t('status.title')}</h2>
      {isPending && <p role="status">{t('status.loading')}</p>}
      {isError && (
        <div role="alert" className={styles.error}>
          <p>{t('status.error')}</p>
          <button type="button" onClick={() => refetch()}>
            {t('status.retry')}
          </button>
        </div>
      )}
      {data && (
        <ul>
          <li>{t('status.apiOk')}</li>
          <li className={data.database ? undefined : styles.error}>
            {data.database ? t('status.databaseOk') : t('status.databaseDown')}
          </li>
        </ul>
      )}
    </section>
  )
}
