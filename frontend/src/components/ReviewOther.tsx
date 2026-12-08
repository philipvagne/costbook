import { useTranslation } from 'react-i18next'
import {
  domId,
  OTHER_KINDS,
  type FieldRef,
  type ItemValues,
  type OtherKind,
  type OtherValues,
} from '../lib/invoiceReview'
import fields from './fields.module.css'
import InvoiceField from './InvoiceField'
import styles from './InvoiceReview.module.css'

type Props = {
  number: number // 1, 2, ... among the other lines
  other: OtherValues
  items: ItemValues[] // what a pant or discount can belong to (only the rows in use)
  errorOf: (ref: FieldRef) => string | undefined
  onChange: (field: keyof OtherValues, value: string) => void
  onTextLeave: () => void // the person left the text box: time to ask for a suggestion
  onLeave: (ref: FieldRef) => void
  onRemove: () => void
}

// One of the "other lines": pant, freight, discount or something else. They are never counted
// in an ingredient's price, except that a discount can be taken off one ingredient's price.
export default function ReviewOther({
  number,
  other,
  items,
  errorOf,
  onChange,
  onTextLeave,
  onLeave,
  onRemove,
}: Props) {
  const { t } = useTranslation()
  const ref = (field: string): FieldRef => ({ group: 'other', key: other.key, field })
  const kindId = domId(ref('kind'))
  const attachId = domId(ref('attachesTo'))
  const attachError = errorOf(ref('attachesTo'))
  const canAttach = other.kind === 'pant' || other.kind === 'discount'

  return (
    <fieldset className={styles.rowBox}>
      <legend>{t('invoices.review.otherHeading', { n: number })}</legend>
      <div className={fields.field}>
        <label htmlFor={kindId}>{t('invoices.kindLabel')}</label>
        <select
          id={kindId}
          aria-describedby={other.suggested ? `${kindId}-hint` : undefined}
          value={other.kind}
          onChange={(event) => onChange('kind', event.target.value as OtherKind)}
        >
          {OTHER_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {t(`invoices.kind.${kind}`)}
            </option>
          ))}
        </select>
        {other.suggested && (
          <p id={`${kindId}-hint`} className={fields.hint}>
            {t(`invoices.suggested.${other.suggested}`)}
          </p>
        )}
      </div>
      <div className={styles.row}>
        <InvoiceField
          id={domId(ref('text'))}
          label={t('invoices.textLabel')}
          value={other.text}
          onChange={(value) => onChange('text', value)}
          onBlur={() => {
            onLeave(ref('text'))
            onTextLeave()
          }}
          errorCode={errorOf(ref('text'))}
        />
        <InvoiceField
          id={domId(ref('total'))}
          label={t('invoices.lineTotalLabel')}
          value={other.total}
          onChange={(value) => onChange('total', value)}
          onBlur={() => onLeave(ref('total'))}
          errorCode={errorOf(ref('total'))}
          hint={t('invoices.signedHint')}
          inputMode="decimal"
        />
      </div>
      {canAttach && (
        <div className={fields.field}>
          <label htmlFor={attachId}>{t('invoices.review.appliesLabel')}</label>
          <select
            id={attachId}
            aria-describedby={`${attachId}-hint${attachError ? ` ${attachId}-error` : ''}`}
            aria-invalid={attachError ? true : undefined}
            value={other.attachesTo}
            onChange={(event) => onChange('attachesTo', event.target.value)}
          >
            <option value="">{t('invoices.discountForNone')}</option>
            {items.map((item, index) => (
              <option key={item.key} value={String(item.key)}>
                {[t('invoices.lineHeading', { n: index + 1 }), item.ingredientText.trim()]
                  .filter(Boolean)
                  .join(' – ')}
              </option>
            ))}
          </select>
          <p id={`${attachId}-hint`} className={fields.hint}>
            {t(`invoices.review.appliesHint.${other.kind}`)}
          </p>
          {attachError && (
            <p id={`${attachId}-error`} role="alert" className={fields.error}>
              {t(`errors.${attachError}`, { defaultValue: t('errors.unknown') })}
            </p>
          )}
        </div>
      )}
      <div className={styles.actions}>
        <button
          type="button"
          onClick={onRemove}
          aria-label={t('invoices.review.removeOther', { n: number })}
        >
          {t('invoices.removeLineButton')}
        </button>
      </div>
    </fieldset>
  )
}
