import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import type { Units, useAddPrice } from '../api/ingredients'
import { tidyAmount } from '../lib/amounts'
import { fieldOfError } from '../lib/fieldOfError'
import { priceSentence } from '../lib/priceText'
import { DEFAULT_UNIT, type Family } from '../lib/units'
import { useGuardedSend } from '../lib/useGuardedSend'
import ErrorMessage from './ErrorMessage'
import fields from './fields.module.css'
import PriceFields, { type PriceField, type PriceValues } from './PriceFields'

type Props = {
  add: ReturnType<typeof useAddPrice> // the page fetches; this form only fills in
  family: Family // fixed for an existing ingredient, so the unit list follows it
  units: Units | undefined
  today: string
  locked: boolean // an archived ingredient takes no new prices
}

// Add a price to an ingredient that exists. The fields are the same ones the "new ingredient"
// form uses (PriceFields).
export default function AddPriceForm({ add, family, units, today, locked }: Props) {
  const { t, i18n } = useTranslation()
  const empty = { price: '', packs: '', size: '', unit: DEFAULT_UNIT[family] }
  const [values, setValues] = useState<PriceValues>({ ...empty, date: today })
  const [saved, setSaved] = useState('')
  // An archived ingredient takes no prices, so an old "Saved" line must not stay next to the locked form.
  if (locked && saved) setSaved('')
  const { busy, send } = useGuardedSend()

  const code = add.error instanceof ApiError ? add.error.code : null
  const errorField = code ? fieldOfError(code) : null

  // After an error, the cursor goes to the field it is about (not while the fields are locked).
  useEffect(() => {
    if (errorField && !busy) document.getElementById(`ingredient-${errorField}`)?.focus()
  }, [add.error, errorField, busy])

  function edit(field: PriceField, value: string) {
    if (busy) return
    setValues({ ...values, [field]: value })
    add.reset()
    setSaved('')
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(
      () =>
        add.mutateAsync({
          price: tidyAmount(values.price),
          packs: tidyAmount(values.packs),
          pack_size: tidyAmount(values.size),
          pack_unit: values.unit,
          effective_on: values.date,
        }),
      (answer) => {
        const now = priceSentence(answer.current_price.shown, t, i18n.language)
        // An older date does not become the current price: say so, so it is not a surprise.
        setSaved(
          answer.price.id === answer.current_price.id
            ? t('ingredients.priceSaved', { price: now })
            : t('ingredients.priceSavedOlder', { price: now }),
        )
        // Keep the date (the next one is often the same), clear the rest.
        setValues({ ...empty, date: values.date })
      },
    )
  }

  return (
    <form onSubmit={onSubmit}>
      <fieldset disabled={busy || locked} className={fields.bare}>
        <legend>{t('ingredients.addPriceTitle')}</legend>
        <PriceFields
          values={values}
          onChange={edit}
          family={family}
          units={units}
          today={today}
          errorCode={code}
        />
        {add.isError && !errorField && <ErrorMessage error={add.error} />}
        {saved && <p role="status">{saved}</p>}
        <button type="submit">
          {add.isPending ? t('ingredients.saving') : t('ingredients.save')}
        </button>
      </fieldset>
    </form>
  )
}
