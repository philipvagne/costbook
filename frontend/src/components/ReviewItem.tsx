import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import AiTag, { aiHintId } from './AiTag'
import type { Ingredient, Units } from '../api/ingredients'
import { domId, ingredientNamed, type FieldRef, type ItemValues } from '../lib/invoiceReview'
import { FAMILIES, unitsOfFamily, type Family } from '../lib/units'
import fields from './fields.module.css'
import InvoiceField from './InvoiceField'
import styles from './InvoiceReview.module.css'

type Props = {
  number: number // 1, 2, 3 ... as the API counts the lines
  item: ItemValues
  ingredients: Ingredient[]
  units: Units | undefined
  belowIngredient?: ReactNode // for example the quick-add of a new ingredient
  listId: string // the <datalist> with the venue's ingredient names
  errorOf: (ref: FieldRef) => string | undefined
  aiOf: (ref: FieldRef) => boolean
  onChecked: () => void // "I have checked this line": its AI marks go away
  onChange: (field: keyof ItemValues, value: string) => void
  onLeave: (ref: FieldRef) => void
  onTextLeave: () => void // the person left the text box: time to ask for a suggestion
  onRemove: () => void
}

// One ingredient line, with the four boxes that matter: which ingredient, how many packs, how
// big each pack is, and what the line cost. The rest sits behind "more". The ingredient box is a
// text box with the browser's own suggestion list, so typing "lä" finds "Läsk".
export default function ReviewItem({
  number,
  item,
  ingredients,
  units,
  listId,
  belowIngredient,
  errorOf,
  aiOf,
  onChecked,
  onChange,
  onLeave,
  onTextLeave,
  onRemove,
}: Props) {
  const { t } = useTranslation()
  const ref = (field: string): FieldRef => ({ group: 'item', key: item.key, field })
  const box = (field: keyof ItemValues, name: string) => ({
    id: domId(ref(name)),
    value: item[field] as string,
    onChange: (value: string) => onChange(field, value),
    onBlur: () => onLeave(ref(name)),
    errorCode: errorOf(ref(name)),
    ai: aiOf(ref(name)) && (item[field] as string) !== '',
  })
  const chosen = ingredientNamed(item.ingredientText, ingredients)
  const unitOptions = chosen ? unitsOfFamily(units, chosen.unit_family as Family) : []
  const unitId = domId(ref('unit'))
  const unitError = errorOf(ref('unit'))
  const unitAi = aiOf(ref('unit'))
  const rowHasAi = [
    'ingredient',
    'packs',
    'size',
    'unit',
    'total',
    'text',
    'momsRate',
    'pant',
  ].some((field) => aiOf(ref(field)))
  // A problem in a box behind "more" opens it, so the message is never hidden.
  const hiddenError = ['text', 'momsRate', 'pant'].some((field) => errorOf(ref(field)))

  return (
    <fieldset className={styles.rowBox}>
      <legend>{t('invoices.lineHeading', { n: number })}</legend>
      <InvoiceField
        label={t('invoices.ingredientLabel')}
        list={listId}
        {...box('ingredientText', 'ingredient')}
      />
      {belowIngredient}
      <div className={styles.row}>
        <InvoiceField
          label={t('invoices.packsLabel')}
          inputMode="numeric"
          {...box('packs', 'packs')}
        />
        <InvoiceField
          label={t('invoices.sizeLabel')}
          inputMode="decimal"
          {...box('size', 'size')}
        />
        <div className={fields.field}>
          <label htmlFor={unitId}>{t('invoices.unitLabel')}</label>
          {unitAi && <AiTag id={unitId} />}
          <select
            id={unitId}
            data-ai={unitAi ? 'true' : undefined}
            aria-invalid={unitError ? true : undefined}
            aria-describedby={
              [unitError ? `${unitId}-error` : '', unitAi ? aiHintId(unitId) : '']
                .filter(Boolean)
                .join(' ') || undefined
            }
            value={item.unit}
            onChange={(event) => onChange('unit', event.target.value)}
          >
            {item.unit === '' && <option value="">{t('invoices.review.pickUnit')}</option>}
            {chosen
              ? unitOptions.map((unit) => (
                  <option key={unit} value={unit}>
                    {t(`units.${unit}`)}
                  </option>
                ))
              : // No ingredient chosen yet: every unit, grouped. The unit then decides what kind
                // a new ingredient gets (see NewIngredientInline).
                FAMILIES.map((family) => (
                  <optgroup key={family} label={t(`ingredients.kind.${family}`)}>
                    {unitsOfFamily(units, family).map((unit) => (
                      <option key={unit} value={unit}>
                        {t(`units.${unit}`)}
                      </option>
                    ))}
                  </optgroup>
                ))}
          </select>
          {unitError && (
            <p id={`${unitId}-error`} role="alert" className={fields.error}>
              {t(`errors.${unitError}`, { defaultValue: t('errors.unknown') })}
            </p>
          )}
        </div>
        <InvoiceField
          label={t('invoices.lineTotalLabel')}
          inputMode="decimal"
          {...box('total', 'total')}
        />
      </div>
      <details className={styles.more} open={hiddenError || undefined}>
        <summary>{t('invoices.review.more')}</summary>
        <InvoiceField
          label={t('invoices.textLabel')}
          hint={t('invoices.review.textHint')}
          {...box('text', 'text')}
          onBlur={() => {
            onLeave(ref('text'))
            onTextLeave()
          }}
        />
        <div className={styles.row}>
          <InvoiceField
            label={t('invoices.momsRateLabel')}
            inputMode="decimal"
            {...box('momsRate', 'momsRate')}
          />
          <InvoiceField
            label={t('invoices.pantLabel')}
            hint={t('invoices.pantHint')}
            inputMode="decimal"
            {...box('pant', 'pant')}
          />
        </div>
      </details>
      <div className={styles.actions}>
        {rowHasAi && (
          <button
            type="button"
            onClick={onChecked}
            aria-label={t('invoices.review.ai.checkedRow', { n: number })}
          >
            {t('invoices.review.ai.checked')}
          </button>
        )}
        <button
          type="button"
          onClick={onRemove}
          aria-label={t('invoices.removeLine', { n: number })}
        >
          {t('invoices.removeLineButton')}
        </button>
      </div>
    </fieldset>
  )
}
