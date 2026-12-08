import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useChangeSettings, useSettings } from '../api/settings'
import ErrorMessage from '../components/ErrorMessage'
import fields from '../components/fields.module.css'
import LoadError from '../components/LoadError'
import { useGuardedSend } from '../lib/useGuardedSend'

// The venue's settings. One so far: add new ingredients automatically when an invoice is saved.
// It is off until an owner turns it on. Anyone in the venue can read it; the box is locked for
// everyone who may not change it.
export default function SettingsPage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  const settings = useSettings(venueId)
  const change = useChangeSettings(venueId)
  const { busy, send } = useGuardedSend()
  const [saved, setSaved] = useState(false)

  if (settings.error)
    return <LoadError error={settings.error} retry={() => void settings.refetch()} />
  if (!settings.data) return <p role="status">{t('settings.loading')}</p>
  const { auto_add_ingredients: on, can_change: mayChange } = settings.data

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}`}>{t('settings.back')}</Link>
      </p>
      <h2>{t('settings.title')}</h2>
      <div className={fields.group}>
        <label>
          <input
            type="checkbox"
            checked={on}
            disabled={!mayChange || busy}
            aria-describedby="auto-add-help"
            onChange={(event) => {
              setSaved(false)
              void send(
                () => change.mutateAsync(event.target.checked),
                () => setSaved(true),
              )
            }}
          />{' '}
          {t('settings.autoAdd')}
        </label>
        <p id="auto-add-help" className={fields.hint}>
          {t('settings.autoAddHelp')}
        </p>
        {!mayChange && <p>{t('settings.readOnly')}</p>}
      </div>
      {change.isError && <ErrorMessage error={change.error} />}
      {saved && <p role="status">{on ? t('settings.savedOn') : t('settings.savedOff')}</p>}
    </section>
  )
}
