import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import { type NewIngredient, type Units, type useCreateIngredient } from '../api/ingredients'
import { tidyAmount } from '../lib/amounts'
import { fieldOfError } from '../lib/fieldOfError'
import { priceSentence } from '../lib/priceText'
import { DEFAULT_UNIT, FAMILIES, unitAfterKindChange, type Family } from '../lib/units'
import { useGuardedSend } from '../lib/useGuardedSend'
import ErrorMessage from './ErrorMessage'
import fields from './fields.module.css'
import styles from './IngredientForm.module.css'
import PriceFields, { type PriceField, type PriceValues } from './PriceFields'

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
  const [price, setPrice] = useState<PriceValues>({
    price: '',
    packs: '',
    size: '',
    unit: DEFAULT_UNIT.volume,
    date: today,
  })
  const [saved, setSaved] = useState('')
  const { busy, send } = useGuardedSend()

  const code = create.error instanceof ApiError ? create.error.code : null
  const errorField = code ? fieldOfError(code) : null

  // After an error, put the cursor in the field it is about (the field ids are made by
  // PriceFields and below). Not while the fields are still locked: a locked field cannot take it.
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
    setPrice({ ...price, unit: unitAfterKindChange(price.unit, next, units) })
    create.reset()
  }

  // Typing in a field wipes the old error and the old "saved" line.
  function editName(value: string) {
    if (busy) return
    setName(value)
    create.reset()
    setSaved('')
  }
  function editPrice(field: PriceField, value: string) {
    if (busy) return
    setPrice({ ...price, [field]: value })
    create.reset()
    setSaved('')
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body: NewIngredient = { name: name.trim(), unit_family: kind }
    if (withPrice) {
      body.first_price = {
        price: tidyAmount(price.price),
        packs: tidyAmount(price.packs),
        pack_size: tidyAmount(price.size),
        pack_unit: price.unit,
        effective_on: price.date,
      }
    }
    void send(
      () => create.mutateAsync(body),
      (created) => {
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
        setPrice({ price: '', packs: '', size: '', unit: DEFAULT_UNIT[kind], date: price.date })
      },
    )
  }

  const nameFailed = errorField === 'name'

  return (
    <form onSubmit={onSubmit} className={styles.form}>
      <fieldset disabled={busy} className={styles.bare}>
        <div className={fields.field}>
          <label htmlFor="ingredient-name">{t('ingredients.nameLabel')}</label>
          <input
            id="ingredient-name"
            aria-invalid={nameFailed || undefined}
            aria-describedby={nameFailed ? 'name-error' : undefined}
            type="text"
            placeholder={t('ingredients.namePlaceholder')}
            value={name}
            onChange={(event) => editName(event.target.value)}
          />
          {nameFailed && code && (
            <p id="name-error" role="alert" className={fields.error}>
              {t(`errors.${code}`, { defaultValue: t('errors.unknown') })}
            </p>
          )}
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
          {kind === 'count' && <p className={fields.hint}>{t('ingredients.countHint')}</p>}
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
          <PriceFields
            values={price}
            onChange={editPrice}
            family={kind}
            units={units}
            today={today}
            errorCode={code}
          />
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
