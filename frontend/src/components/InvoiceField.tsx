import { useTranslation } from 'react-i18next'
import styles from './fields.module.css'

type Props = {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  onBlur?: () => void // when the person leaves the box
  errorCode?: string // the API's code for this box, shown right under it
  hint?: string
  inputMode?: 'decimal' | 'numeric' | 'text'
  type?: 'text' | 'date'
  max?: string
  list?: string // the id of a <datalist> with suggestions for this box
}

// One labelled box with its own error message. Used by the header and the lines of an invoice.
export default function InvoiceField({
  id,
  label,
  value,
  onChange,
  onBlur,
  errorCode,
  hint,
  inputMode = 'text',
  type = 'text',
  max,
  list,
}: Props) {
  const { t } = useTranslation()
  const describedBy = [errorCode ? `${id}-error` : '', hint ? `${id}-hint` : '']
    .filter(Boolean)
    .join(' ')
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type={type}
        max={max}
        list={list}
        inputMode={type === 'text' ? inputMode : undefined}
        autoComplete="off"
        aria-invalid={errorCode ? true : undefined}
        aria-describedby={describedBy || undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onBlur}
      />
      {hint && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
      {errorCode && (
        <p id={`${id}-error`} role="alert" className={styles.error}>
          {t(`errors.${errorCode}`, { defaultValue: t('errors.unknown') })}
        </p>
      )}
    </div>
  )
}
