import { useTranslation } from 'react-i18next'
import { domId, type FieldRef, type HeaderValues } from '../lib/invoiceReview'
import InvoiceField from './InvoiceField'
import styles from './InvoiceReview.module.css'

type Props = {
  header: HeaderValues
  today: string
  errorOf: (ref: FieldRef) => string | undefined
  aiOf: (ref: FieldRef) => boolean // is this box a not-yet-checked AI value?
  onChange: (field: keyof HeaderValues, value: string) => void
  onLeave: (ref: FieldRef) => void
}

// The top of the invoice: who sent it, its number and date, and the total as printed on it.
// The total may stay blank. The rarer amounts sit behind "more", so the screen stays short.
export default function ReviewHeader({ header, today, errorOf, aiOf, onChange, onLeave }: Props) {
  const { t } = useTranslation()
  const box = (field: keyof HeaderValues, name: string) => {
    const ref: FieldRef = { group: 'header', key: 0, field: name }
    return {
      id: domId(ref),
      value: header[field],
      onChange: (value: string) => onChange(field, value),
      onBlur: () => onLeave(ref),
      errorCode: errorOf(ref),
      ai: aiOf(ref),
    }
  }
  return (
    <fieldset className={styles.rowBox}>
      <legend>{t('invoices.headerLegend')}</legend>
      <InvoiceField label={t('invoices.supplierLabel')} {...box('supplier', 'supplier')} />
      <div className={styles.row}>
        <InvoiceField
          label={t('invoices.numberLabel')}
          hint={t('invoices.numberHint')}
          {...box('number', 'number')}
        />
        <InvoiceField
          label={t('invoices.dateLabel')}
          type="date"
          max={today}
          {...box('date', 'date')}
        />
      </div>
      <InvoiceField
        label={t('invoices.totalExMomsLabel')}
        hint={t('invoices.totalExMomsHint')}
        inputMode="decimal"
        {...box('totalExMoms', 'totalExMoms')}
      />
      <details
        className={styles.more}
        open={
          ['momsTotal', 'rounding', 'totalToPay'].some((f) =>
            errorOf({ group: 'header', key: 0, field: f }),
          ) || undefined
        }
      >
        <summary>{t('invoices.review.moreHeader')}</summary>
        <div className={styles.row}>
          <InvoiceField
            label={t('invoices.momsTotalLabel')}
            hint={t('invoices.optionalHint')}
            inputMode="decimal"
            {...box('momsTotal', 'momsTotal')}
          />
          <InvoiceField
            label={t('invoices.roundingLabel')}
            hint={t('invoices.optionalHint')}
            inputMode="decimal"
            {...box('rounding', 'rounding')}
          />
          <InvoiceField
            label={t('invoices.totalToPayLabel')}
            hint={t('invoices.optionalHint')}
            inputMode="decimal"
            {...box('totalToPay', 'totalToPay')}
          />
        </div>
      </details>
    </fieldset>
  )
}
