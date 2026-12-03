import { useTranslation } from 'react-i18next'
import styles from './App.module.css'
import LanguageSwitch from './components/LanguageSwitch'
import StatusPage from './components/StatusPage'

// A component is a function that returns what should appear on screen (written in JSX,
// which looks like HTML). App is the top one; it places the smaller components.
function App() {
  const { t } = useTranslation()

  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <h1>{t('appName')}</h1>
        <LanguageSwitch />
      </header>
      <StatusPage />
    </main>
  )
}

export default App
