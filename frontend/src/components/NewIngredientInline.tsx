import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Ingredient, Units, useCreateIngredient } from '../api/ingredients'
import { familyOfUnit } from '../lib/units'
import { useGuardedSend } from '../lib/useGuardedSend'
import ErrorMessage from './ErrorMessage'
import fields from './fields.module.css'

type Props = {
  suggestedName: string // the typed text (M3.5: the invoice's own text for a line the app could not match)
  unit: string // the unit chosen on the line: it decides volume, weight or count
  units: Units
  create: ReturnType<typeof useCreateIngredient>
  onCreated: (ingredient: Ingredient) => void
}

// "Create <name> as a new ingredient", right next to the line that needs it. It makes the
// ingredient only (never a price). The name can be changed here before the click. The block
// is drawn with a `key` of the suggested name, so a new typed text starts it afresh.
export default function NewIngredientInline({
  suggestedName,
  unit,
  units,
  create,
  onCreated,
}: Props) {
  const { t } = useTranslation()
  const id = useId()
  const [name, setName] = useState(suggestedName.trim())
  const [error, setError] = useState<unknown>(null)
  const { busy, send } = useGuardedSend()
  const family = familyOfUnit(unit, units)
  const clean = name.trim()

  function make() {
    if (!family || clean === '') return
    setError(null)
    void send(
      async () => {
        try {
          return await create.mutateAsync({ name: clean, unit_family: family })
        } catch (failure) {
          setError(failure) // shown here, by this block only
          throw failure
        }
      },
      (made) => onCreated(made as Ingredient),
    )
  }

  return (
    <div className={fields.group}>
      <div className={fields.field}>
        <label htmlFor={`${id}-name`}>{t('invoices.review.quick.nameLabel')}</label>
        <input
          id={`${id}-name`}
          type="text"
          autoComplete="off"
          value={name}
          maxLength={100} // the API's limit for a name
          aria-describedby={`${id}-hint`}
          disabled={busy}
          onChange={(event) => {
            setName(event.target.value)
            setError(null)
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault() // Enter must not save the whole invoice
              make()
            }
          }}
        />
        <p id={`${id}-hint`} className={fields.hint}>
          {t('invoices.review.quick.hint', {
            unit: t(`units.${unit}`, { defaultValue: unit }),
            kind: family ? t(`ingredients.kind.${family}`) : '',
          })}
        </p>
      </div>
      {error ? <ErrorMessage error={error} /> : null}
      <div>
        <button type="button" disabled={busy || clean === ''} onClick={make}>
          {t('invoices.review.quick.create', { name: clean })}
        </button>
      </div>
    </div>
  )
}
