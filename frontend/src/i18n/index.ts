import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './en.json'
import sv from './sv.json'

export const LANGUAGES = ['sv', 'en'] as const
export type Language = (typeof LANGUAGES)[number]

const STORAGE_KEY = 'language'

function startLanguage(): Language {
  const saved = localStorage.getItem(STORAGE_KEY)
  return saved === 'en' ? 'en' : 'sv' // Swedish is the default
}

// i18next keeps one dictionary per language and looks text up by key, e.g. t('status.title').
i18n.use(initReactI18next).init({
  resources: { sv: { translation: sv }, en: { translation: en } },
  lng: startLanguage(),
  fallbackLng: 'sv',
  interpolation: { escapeValue: false }, // React already escapes text for us
})

// Whenever the language changes, remember it and tell the browser (screen readers use this).
function onLanguageChanged(language: string) {
  localStorage.setItem(STORAGE_KEY, language)
  document.documentElement.lang = language
}
i18n.on('languageChanged', onLanguageChanged)
document.documentElement.lang = i18n.language

export default i18n
