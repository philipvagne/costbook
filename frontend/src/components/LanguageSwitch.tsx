import { useTranslation } from 'react-i18next'
import { LANGUAGES } from '../i18n'
import styles from './LanguageSwitch.module.css'

export default function LanguageSwitch() {
  // useTranslation is a "hook": a function whose name starts with "use" that lets a component
  // tap into something shared. Here it gives us t() for text and i18n to change language.
  // The component re-renders by itself when the language changes.
  const { t, i18n } = useTranslation()

  return (
    <div className={styles.switch} role="group" aria-label={t('language.label')}>
      {LANGUAGES.map((language) => (
        <button
          key={language}
          type="button"
          className={styles.button}
          aria-pressed={i18n.language === language}
          onClick={() => i18n.changeLanguage(language)}
        >
          {t(`language.${language}`)}
        </button>
      ))}
    </div>
  )
}
