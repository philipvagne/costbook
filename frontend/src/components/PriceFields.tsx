import { useTranslation } from 'react-i18next'
import type { Units } from '../api/ingredients'
import { hasSpaceInside } from '../lib/amounts'
import { fieldOfError, type Field } from '../lib/fieldOfError'
import { unitsOfFamily, type Family } from '../lib/units'
import styles from './fields.module.css'

export type PriceValues = { price: string; packs: string; size: string; unit: string; date: string }
export type PriceField = Exclude<Field, 'name'>

type Props = {
  values: PriceValues
  onChange: (field: PriceField, value: string) => void
  family: Family // fixed: the unit list follows it
  units: Units | undefined
  today: string // the latest date the date box allows
  errorCode: string | null // the API's error code, shown at the field it is about
}

// The price part of a form: price, packs, size with unit, date. Used by the "new ingredient"
// form and by "add a price" on an existing ingredient, so the fields exist only once.
// Nothing is checked here while typing; the API is the judge.
export default function PriceFields({ values, onChange, family, units, today, errorCode }: Props) {
  const { t } = useTranslation()
  const errorField = errorCode ? fieldOfError(errorCode) : null

  // Ties a field to its error message (for screen readers) and marks it as wrong.
  function describe(field: PriceField, hintId?: string) {
    const failed = errorField === field
    const ids = [failed ? `${field}-error` : '', hintId ?? ''].filter(Boolean).join(' ')
    return {
      id: `ingredient-${field}`,
      'aria-invalid': failed || undefined,
      'aria-describedby': ids || undefined,
    }
  }
  function fieldError(field: PriceField) {
    return errorField === field && errorCode ? (
      <p id={`${field}-error`} role="alert" className={styles.error}>
        {t(`errors.${errorCode}`, { defaultValue: t('errors.unknown') })}
      </p>
    ) : null
  }
  const spaceHint = (text: string) =>
    hasSpaceInside(text) && <p className={styles.hint}>{t('ingredients.spaceHint')}</p>

  const unitOptions = unitsOfFamily(units, family)
  if (!unitOptions.includes(values.unit)) unitOptions.unshift(values.unit) // until the list arrives

  return (
    <fieldset className={styles.group}>
      <legend>{t('ingredients.priceLegend')}</legend>
      <div className={styles.field}>
        <label htmlFor="ingredient-price">{t('ingredients.priceLabel')}</label>
        <input
          {...describe('price', 'price-help')}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          value={values.price}
          onChange={(event) => onChange('price', event.target.value)}
        />
        <p id="price-help" className={styles.hint}>
          {t('ingredients.priceHelp')}
        </p>
        {spaceHint(values.price)}
        {fieldError('price')}
      </div>
      <div className={styles.field}>
        <label htmlFor="ingredient-packs">{t('ingredients.packsLabel')}</label>
        <input
          {...describe('packs')}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          value={values.packs}
          onChange={(event) => onChange('packs', event.target.value)}
        />
        {spaceHint(values.packs)}
        {fieldError('packs')}
      </div>
      <div className={styles.sizeRow}>
        <div className={styles.field}>
          <label htmlFor="ingredient-size">{t('ingredients.sizeLabel')}</label>
          <input
            {...describe('size')}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={values.size}
            onChange={(event) => onChange('size', event.target.value)}
          />
        </div>
        <div className={styles.field}>
          <label htmlFor="ingredient-unit">{t('ingredients.unitLabel')}</label>
          <select
            {...describe('unit')}
            value={values.unit}
            onChange={(event) => onChange('unit', event.target.value)}
          >
            {unitOptions.map((option) => (
              <option key={option} value={option}>
                {t(`units.${option}`)}
              </option>
            ))}
          </select>
        </div>
      </div>
      {spaceHint(values.size)}
      {fieldError('size')}
      {fieldError('unit')}
      <div className={styles.field}>
        <label htmlFor="ingredient-date">{t('ingredients.dateLabel')}</label>
        <input
          {...describe('date')}
          type="date"
          max={today}
          value={values.date}
          onChange={(event) => onChange('date', event.target.value)}
        />
        {fieldError('date')}
      </div>
    </fieldset>
  )
}
