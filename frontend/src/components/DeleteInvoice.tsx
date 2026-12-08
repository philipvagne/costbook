import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { useDeleteInvoice } from '../api/invoices'
import { useGuardedSend } from '../lib/useGuardedSend'
import ErrorMessage from './ErrorMessage'

type Props = {
  remove: ReturnType<typeof useDeleteInvoice> // the page owns the request
  priceCount: number // how many prices this invoice made (and so how many go away)
  onDeleted: () => void
}

// Deleting takes two steps, in the page (no browser pop-up). The question says that the prices
// the invoice made go away too, because that changes what ingredients cost.
export default function DeleteInvoice({ remove, priceCount, onDeleted }: Props) {
  const { t } = useTranslation()
  const [asking, setAsking] = useState(false)
  const { busy, send } = useGuardedSend()

  if (!asking) {
    return (
      <>
        <button
          type="button"
          onClick={() => {
            remove.reset()
            setAsking(true)
          }}
        >
          {t('invoices.deleteButton')}
        </button>
        {remove.isError && <ErrorMessage error={remove.error} />}
      </>
    )
  }
  return (
    <div role="group" aria-label={t('invoices.deleteAsk', { count: priceCount })}>
      <p>{t('invoices.deleteAsk', { count: priceCount })}</p>
      <button
        type="button"
        disabled={busy}
        onClick={() => void send(() => remove.mutateAsync(), onDeleted)}
      >
        {busy ? t('invoices.deleting') : t('invoices.deleteYes')}
      </button>{' '}
      <button type="button" autoFocus disabled={busy} onClick={() => setAsking(false)}>
        {t('ingredients.cancel')}
      </button>
      {remove.isError && <ErrorMessage error={remove.error} />}
    </div>
  )
}
