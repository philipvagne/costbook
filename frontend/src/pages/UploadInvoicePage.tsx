import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useCreateIngredient, useIngredients, useUnits } from '../api/ingredients'
import { useUploadInvoice, type UploadAnswer } from '../api/imports'
import { useCheckInvoice, useSaveInvoice } from '../api/invoices'
import { useSuggest } from '../api/matches'
import { useSettings } from '../api/settings'
import ErrorMessage from '../components/ErrorMessage'
import InvoiceReview from '../components/InvoiceReview'
import LoadError from '../components/LoadError'
import { stockholmToday } from '../lib/format'
import { useGuardedSend } from '../lib/useGuardedSend'
import { toInitialDraft } from '../lib/uploadDraft'
import styles from './UploadInvoicePage.module.css'

// The browser remembers one yes/no fact, nothing else: that this person has read the notice.
// (Before a real reader of invoices is switched on, this must move to the server, per user.)
export const NOTICE_KEY = 'costbook.uploadNoticeSeen'

function noticeSeen(): boolean {
  try {
    return window.localStorage.getItem(NOTICE_KEY) === 'yes'
  } catch {
    return false
  }
}

// The person's own file, shown next to the table. It exists only in the browser's memory (an
// object URL): it is never stored and never sent anywhere except to be read once.
function FilePreview({ url, type }: { url: string; type: string }) {
  const { t } = useTranslation()
  const wide =
    typeof window.matchMedia === 'function' && window.matchMedia('(min-width: 70rem)').matches
  return (
    <details className={styles.file} open={wide}>
      <summary>{t('invoices.upload.showFile')}</summary>
      <p>
        <a href={url} target="_blank" rel="noopener noreferrer">
          {t('invoices.upload.openInTab')}
        </a>
      </p>
      {type === 'application/pdf' ? (
        // #view=FitH: the PDF viewer opens at the width of the box, so the text is readable.
        <iframe
          className={styles.preview}
          src={`${url}#view=FitH`}
          title={t('invoices.upload.fileTitle')}
        />
      ) : (
        // A click on the picture opens it in a new tab, where the browser can zoom it.
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={t('invoices.upload.openInTab')}
        >
          <img className={styles.preview} src={url} alt={t('invoices.upload.fileAlt')} />
        </a>
      )}
    </details>
  )
}

type Result = { answer: UploadAnswer; url: string; type: string }

// Read in an invoice: take a photo or choose a file, get a draft, correct it, save it. This page
// owns the requests; the review screen is the same one the typed invoices use.
export default function UploadInvoicePage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  const ingredients = useIngredients(venueId, true)
  const units = useUnits()
  const settings = useSettings(venueId)
  const upload = useUploadInvoice(venueId)
  const check = useCheckInvoice(venueId)
  const save = useSaveInvoice(venueId)
  const suggest = useSuggest(venueId)
  const createIngredient = useCreateIngredient(venueId)
  const [today] = useState(() => stockholmToday())
  const [seen, setSeen] = useState(noticeSeen)
  const [ticked, setTicked] = useState(false)
  const [result, setResult] = useState<Result | null>(null)
  const { busy, send } = useGuardedSend()
  const allowed = seen || ticked

  // The object URL of the file lives as long as the answer it belongs to, then it is given back.
  const shownUrl = result?.url
  useEffect(() => {
    return () => {
      if (shownUrl) URL.revokeObjectURL(shownUrl)
    }
  }, [shownUrl])

  const error = ingredients.error ?? units.error ?? settings.error
  if (error) {
    return (
      <LoadError
        error={error}
        retry={() => {
          void ingredients.refetch()
          void units.refetch()
          void settings.refetch()
        }}
      />
    )
  }
  if (!ingredients.data || !units.data || !settings.data)
    return <p role="status">{t('invoices.loading')}</p>

  function choose(file: File | undefined) {
    if (!file || !allowed) return
    if (!seen) {
      try {
        window.localStorage.setItem(NOTICE_KEY, 'yes')
      } catch {
        // not remembered: the notice is shown again next time
      }
      setSeen(true)
    }
    upload.reset()
    setResult(null)
    void send(
      () => upload.mutateAsync(file),
      (answer) => setResult({ answer, url: URL.createObjectURL(file), type: file.type }),
    )
  }

  const back = (
    <p>
      <Link to={`/v/${venueId}/invoices`}>{t('invoices.upload.back')}</Link>
    </p>
  )
  const manual = (
    <p>
      <Link to={`/v/${venueId}/invoices/new`}>{t('invoices.upload.manual')}</Link>
    </p>
  )

  // A draft: the review screen opens already filled in, with the file beside it.
  if (result?.answer.draft) {
    return (
      <section>
        {back}
        <h2>{t('invoices.upload.draftTitle')}</h2>
        <p>{t('invoices.upload.draftIntro')}</p>
        <p>{t('invoices.limits')}</p>
        <div className={styles.sideBySide}>
          <FilePreview url={result.url} type={result.type} />
          <InvoiceReview
            initial={toInitialDraft(result.answer.draft)}
            importBatchId={result.answer.batch_id}
            venueId={venueId}
            check={check}
            save={save}
            suggest={suggest}
            createIngredient={createIngredient}
            autoAdd={settings.data.auto_add_ingredients}
            ingredients={ingredients.data}
            units={units.data}
            today={today}
          />
        </div>
      </section>
    )
  }

  const nothing = result?.answer.document_type
  return (
    <section>
      {back}
      <h2>{t('invoices.upload.title')}</h2>
      <p>{t('invoices.upload.intro')}</p>
      <p className={styles.notice}>{t('invoices.upload.privacy')}</p>
      {!seen && (
        <p>
          <label>
            <input
              type="checkbox"
              checked={ticked}
              onChange={(event) => setTicked(event.target.checked)}
            />{' '}
            {t('invoices.upload.understand')}
          </label>
        </p>
      )}
      <div className={styles.picks}>
        {/* Two boxes on purpose: "capture" opens the camera at once on a phone, so a separate
            box is needed to pick a file or a PDF. On a computer both open the file picker. */}
        <label className={`${styles.pick} ${allowed && !busy ? '' : styles.pickOff}`}>
          {t('invoices.upload.takePhoto')}
          <input
            type="file"
            accept="image/jpeg,image/png"
            capture="environment"
            disabled={!allowed || busy}
            onChange={(event) => {
              choose(event.target.files?.[0])
              event.target.value = ''
            }}
          />
        </label>
        <label className={`${styles.pick} ${allowed && !busy ? '' : styles.pickOff}`}>
          {t('invoices.upload.chooseFile')}
          <input
            type="file"
            accept="application/pdf,image/jpeg,image/png"
            disabled={!allowed || busy}
            onChange={(event) => {
              choose(event.target.files?.[0])
              event.target.value = ''
            }}
          />
        </label>
      </div>
      {!allowed && <p>{t('invoices.upload.tickFirst')}</p>}
      {busy && <p role="status">{t('invoices.upload.reading')}</p>}
      {upload.error && !busy && <ErrorMessage error={upload.error} />}
      {nothing === 'credit_note' && <p role="status">{t('invoices.upload.creditNote')}</p>}
      {nothing === 'other' && <p role="status">{t('invoices.upload.other')}</p>}
      {nothing === 'unreadable' && <p role="status">{t('invoices.upload.unreadable')}</p>}
      {(nothing || upload.error) && !busy && <p>{t('invoices.upload.anotherFile')}</p>}
      {manual}
    </section>
  )
}
