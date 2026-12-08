import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import { type NewIngredient, type Units, type useCreateIngredient } from '../api/ingredients'
import { hasSpaceInside, tidyAmount } from '../lib/amounts'
import { fieldOfError, type Field } from '../lib/fieldOfError'
import { priceSentence } from '../lib/priceText'
import {
  FAMILIES,
  DEFAULT_UNIT,
  unitAfterKindChange,
  unitsOfFamily,
  type Family,
} from '../lib/units'
import ErrorMessage from './ErrorMessage'
import styles from './IngredientForm.module.css'

type Props = {
  create: ReturnType<typeof useCreateIngredient> // the page fetches; this form only fills in
  units: Units | undefined
  today: string // YYYY-MM-DD in Stockholm: the first date and the latest the date box allows
}

// Add an ingredient, and if wanted its first price. Nothing is checked while typing: the API is
// the judge, and its answer is shown next to the field it is about.
export default function IngredientForm({ create, units, today }: Props) {
  const { t, i18n } = useTranslation()
  const [name, setName] = useState('')
  const [kind, setKind] = useState<Family>('volume')
  const [withPrice, setWithPrice] = useState(false)
  const [price, setPrice] = useState('')
  const [packs, setPacks] = useState('')
  const [size, setSize] = useState('')
  const [unit, setUnit] = useState(DEFAULT_UNIT.volume)
  const [date, setDate] = useState(today)
  const [saved, setSaved] = useState('')
  // Set at once when sending starts. (The mutation's own isPending shows up a moment later, so
  // two very fast clicks could both get through.)
  const sending = useRef(false)
  // True from pressing Save until the answer is in: the fields are locked meanwhile, so nothing
  // typed can reset the request that is on its way.
  const [busy, setBusy] = useState(false)

  const code = create.error instanceof ApiError ? create.error.code : null
  const errorField = code ? fieldOfError(code) : null

  // After an error, put the cursor in the field it is about (the field ids are made by describe).
  // (Not while the fields are still locked: a locked field cannot take the cursor.)
  useEffect(() => {
    if (errorField && !busy) document.getElementById(`ingredient-${errorField}`)?.focus()
  }, [create.error, errorField, busy])

  // After a save the cursor goes back to the name, ready for the next ingredient.
  useEffect(() => {
    if (saved && !busy) document.getElementById('ingredient-name')?.focus()
  }, [saved, busy])

  function changeKind(next: Family) {
    if (busy) return
    setKind(next)
    setUnit(unitAfterKindChange(unit, next, units))
    create.reset()
  }

  // Typing in a field wipes the old error and the old "saved" line.
  function edit(change: (value: string) => void, value: string) {
    if (busy) return
    change(value)
    create.reset()
    setSaved('')
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (sending.current) return // never send the same ingredient twice
    sending.current = true
    setBusy(true)
    const body: NewIngredient = { name: name.trim(), unit_family: kind }
    if (withPrice) {
      body.first_price = {
        price: tidyAmount(price),
        packs: tidyAmount(packs),
        pack_size: tidyAmount(size),
        pack_unit: unit,
        effective_on: date,
      }
    }
    try {
      const created = await create.mutateAsync(body)
      const shown = created.current_price?.shown
      setSaved(
        shown
          ? t('ingredients.savedWithPrice', {
              name: created.name,
              price: priceSentence(shown, t, i18n.language),
            })
          : t('ingredients.saved', { name: created.name }),
      )
      // Keep the kind and the date (the next one is often the same), clear the rest.
      setName('')
      setPrice('')
      setPacks('')
      setSize('')
      setUnit(DEFAULT_UNIT[kind])
    } catch {
      // Nothing to do here: the error is in create.error and is shown next to its field.
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  // The props that tie a field to its error message (for screen readers) and mark it as wrong.
  function describe(field: Field, hintId?: string) {
    const failed = errorField === field
    const ids = [failed ? `${field}-error` : '', hintId ?? ''].filter(Boolean).join(' ')
    return {
      id: `ingredient-${field}`,
      'aria-invalid': failed || undefined,
      'aria-describedby': ids || undefined,
    }
  }
  function fieldError(field: Field) {
    return errorField === field && code ? (
      <p id={`${field}-error`} role="alert" className={styles.error}>
        {t(`errors.${code}`, { defaultValue: t('errors.unknown') })}
      </p>
    ) : null
  }

  const unitOptions = unitsOfFamily(units, kind)
  if (!unitOptions.includes(unit)) unitOptions.unshift(unit) // until the unit list has arrived

  return (
    <form onSubmit={onSubmit} className={styles.form}>
      <fieldset disabled={busy} className={styles.bare}>
        <div className={styles.field}>
          <label htmlFor="ingredient-name">{t('ingredients.nameLabel')}</label>
          <input
            {...describe('name')}
            type="text"
            placeholder={t('ingredients.namePlaceholder')}
            value={name}
            onChange={(event) => edit(setName, event.target.value)}
          />
          {fieldError('name')}
        </div>

        <fieldset className={styles.kinds}>
          <legend>{t('ingredients.kind.legend')}</legend>
          {FAMILIES.map((family) => (
            <label key={family} className={styles.kind}>
              <input
                type="radio"
                name="kind"
                checked={kind === family}
                onChange={() => changeKind(family)}
              />
              {t(`ingredients.kind.${family}`)}
            </label>
          ))}
          {kind === 'count' && <p className={styles.hint}>{t('ingredients.countHint')}</p>}
        </fieldset>

        <label className={styles.kind}>
          <input
            type="checkbox"
            checked={withPrice}
            onChange={(event) => setWithPrice(event.target.checked)}
          />
          {t('ingredients.withPrice')}
        </label>

        {withPrice && (
          <fieldset className={styles.price}>
            <legend>{t('ingredients.priceLegend')}</legend>
            <div className={styles.field}>
              <label htmlFor="ingredient-price">{t('ingredients.priceLabel')}</label>
              <input
                {...describe('price', 'price-help')}
                type="text"
                inputMode="decimal"
                autoComplete="off"
                value={price}
                onChange={(event) => edit(setPrice, event.target.value)}
              />
              <p id="price-help" className={styles.hint}>
                {t('ingredients.priceHelp')}
              </p>
              {hasSpaceInside(price) && <p className={styles.hint}>{t('ingredients.spaceHint')}</p>}
              {fieldError('price')}
            </div>
            <div className={styles.field}>
              <label htmlFor="ingredient-packs">{t('ingredients.packsLabel')}</label>
              <input
                {...describe('packs')}
                type="text"
                inputMode="numeric"
                autoComplete="off"
                value={packs}
                onChange={(event) => edit(setPacks, event.target.value)}
              />
              {hasSpaceInside(packs) && <p className={styles.hint}>{t('ingredients.spaceHint')}</p>}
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
                  value={size}
                  onChange={(event) => edit(setSize, event.target.value)}
                />
              </div>
              <div className={styles.field}>
                <label htmlFor="ingredient-unit">{t('ingredients.unitLabel')}</label>
                <select
                  {...describe('unit')}
                  value={unit}
                  onChange={(event) => edit(setUnit, event.target.value)}
                >
                  {unitOptions.map((option) => (
                    <option key={option} value={option}>
                      {t(`units.${option}`)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {hasSpaceInside(size) && <p className={styles.hint}>{t('ingredients.spaceHint')}</p>}
            {fieldError('size')}
            {fieldError('unit')}
            <div className={styles.field}>
              <label htmlFor="ingredient-date">{t('ingredients.dateLabel')}</label>
              <input
                {...describe('date')}
                type="date"
                max={today}
                value={date}
                onChange={(event) => edit(setDate, event.target.value)}
              />
              {fieldError('date')}
            </div>
          </fieldset>
        )}

        {create.isError && !errorField && <ErrorMessage error={create.error} />}
        {saved && (
          <p role="status" className={styles.saved}>
            {saved}
          </p>
        )}
        <button type="submit" disabled={create.isPending || name.trim() === ''}>
          {create.isPending ? t('ingredients.saving') : t('ingredients.save')}
        </button>
      </fieldset>
    </form>
  )
}
