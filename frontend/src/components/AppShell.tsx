import { useTranslation } from 'react-i18next'
import { Link, Outlet } from 'react-router-dom'
import { useLogout, useMe } from '../api/auth'
import styles from './AppShell.module.css'
import ErrorMessage from './ErrorMessage'
import LanguageSwitch from './LanguageSwitch'

// The frame around every page: header with title, language, who is signed in and sign out.
export default function AppShell() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const logout = useLogout()

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <h1>
          <Link to="/">{t('appName')}</Link>
        </h1>
        <div className={styles.tools}>
          <LanguageSwitch />
          {me && (
            <>
              <span>{me.user.email}</span>
              <button type="button" onClick={() => logout.mutate()} disabled={logout.isPending}>
                {t('auth.signOut')}
              </button>
            </>
          )}
        </div>
      </header>
      {logout.error && <ErrorMessage error={logout.error} />}
      <main>
        <Outlet />
      </main>
    </div>
  )
}
