import { useTranslation } from 'react-i18next'
import type { Ingredient, Units } from '../api/ingredients'
import type { Problem } from '../api/errors'
import { codeAt, LINE_KINDS, type LineKind, type LineValues } from '../lib/invoiceDraft'
import { unitsOfFamily, type Family } from '../lib/units'
import fields from './fields.module.css'
import InvoiceField from './InvoiceField'
import styles from './InvoiceForm.module.css'

type Props = {
  number: number // 1, 2, 3 ... as the API counts the lines
  line: LineValues
  ingredients: Ingredient[]
  units: Units | undefined
  earlierIngredientLines: number[] // the numbers a discount line may belong to
  problems: Problem[]
  onChange: (field: keyof LineValues, value: string) => void
  onTextBlur: () => void // the person left the text box: time to ask for suggestions
  onRemove: () => void
}

// One line of an invoice. Which boxes show depends on the kind: only an ingredient line has
// packs, size and unit, and the unit list follows the chosen ingredient's kind (volume, weight,
// count), so a bottle can never get a weight.
export default function InvoiceLineEditor({
  number,
  line,
  ingredients,
  units,
  earlierIngredientLines,
  problems,
  onChange,
  onTextBlur,
  onRemove,
}: Props) {
  const { t } = useTranslation()
  const at = (field: string) => codeAt(problems, number, field)
  const id = (field: string) => `line-${number}-${field}`
  const chosen = ingredients.find((i) => i.id === line.ingredientId)
  const unitOptions = chosen ? unitsOfFamily(units, chosen.unit_family as Family) : []
  const ingredientError = at('ingredient_id')
  const unitError = at('pack_unit')

  return (
    <fieldset className={styles.line}>
      <legend>{t('invoices.lineHeading', { n: number })}</legend>
      <div className={fields.field}>
        <label htmlFor={id('kind')}>{t('invoices.kindLabel')}</label>
        <select
          id={id('kind')}
          aria-describedby={line.suggested ? `${id('kind')}-hint` : undefined}
          value={line.kind}
          onChange={(event) => onChange('kind', event.target.value as LineKind)}
        >
          {LINE_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {t(`invoices.kind.${kind}`)}
            </option>
          ))}
        </select>
        {line.suggested && (
          <p id={`${id('kind')}-hint`} className={fields.hint}>
            {t(`invoices.suggested.${line.suggested}`)}
          </p>
        )}
      </div>
      <InvoiceField
        id={id('text')}
        label={t('invoices.textLabel')}
        value={line.text}
        onChange={(value) => onChange('text', value)}
        onBlur={onTextBlur}
        errorCode={at('text')}
      />
      {line.kind === 'ingredient' && (
        <>
          <div className={fields.field}>
            <label htmlFor={id('ingredient_id')}>{t('invoices.ingredientLabel')}</label>
            <select
              id={id('ingredient_id')}
              aria-invalid={ingredientError ? true : undefined}
              aria-describedby={ingredientError ? `${id('ingredient_id')}-error` : undefined}
              value={line.ingredientId}
              onChange={(event) => onChange('ingredientId', event.target.value)}
            >
              <option value="">{t('invoices.ingredientPick')}</option>
              {ingredients.map((ingredient) => (
                <option key={ingredient.id} value={ingredient.id}>
                  {ingredient.name}
                </option>
              ))}
            </select>
            {ingredientError && (
              <p id={`${id('ingredient_id')}-error`} role="alert" className={fields.error}>
                {t(`errors.${ingredientError}`, { defaultValue: t('errors.unknown') })}
              </p>
            )}
          </div>
          <div className={styles.row}>
            <InvoiceField
              id={id('packs')}
              label={t('invoices.packsLabel')}
              value={line.packs}
              onChange={(value) => onChange('packs', value)}
              errorCode={at('packs')}
              inputMode="numeric"
            />
            <InvoiceField
              id={id('pack_size')}
              label={t('invoices.sizeLabel')}
              value={line.size}
              onChange={(value) => onChange('size', value)}
              errorCode={at('pack_size')}
              inputMode="decimal"
            />
            <div className={fields.field}>
              <label htmlFor={id('pack_unit')}>{t('invoices.unitLabel')}</label>
              <select
                id={id('pack_unit')}
                aria-invalid={unitError ? true : undefined}
                aria-describedby={unitError ? `${id('pack_unit')}-error` : undefined}
                value={line.unit}
                disabled={!chosen}
                onChange={(event) => onChange('unit', event.target.value)}
              >
                {unitOptions.map((unit) => (
                  <option key={unit} value={unit}>
                    {t(`units.${unit}`)}
                  </option>
                ))}
              </select>
              {unitError && (
                <p id={`${id('pack_unit')}-error`} role="alert" className={fields.error}>
                  {t(`errors.${unitError}`, { defaultValue: t('errors.unknown') })}
                </p>
              )}
            </div>
          </div>
        </>
      )}
      {line.kind === 'discount' && (
        <div className={fields.field}>
          <label htmlFor={id('attaches_to_line')}>{t('invoices.discountForLabel')}</label>
          <select
            id={id('attaches_to_line')}
            aria-describedby={[
              `${id('attaches_to_line')}-hint`,
              at('attaches_to_line') ? `${id('attaches_to_line')}-error` : '',
            ]
              .filter(Boolean)
              .join(' ')}
            aria-invalid={at('attaches_to_line') ? true : undefined}
            value={line.discountFor}
            onChange={(event) => onChange('discountFor', event.target.value)}
          >
            <option value="">{t('invoices.discountForNone')}</option>
            {earlierIngredientLines.map((n) => (
              <option key={n} value={String(n)}>
                {t('invoices.lineHeading', { n })}
              </option>
            ))}
          </select>
          <p id={`${id('attaches_to_line')}-hint`} className={fields.hint}>
            {t('invoices.discountForHint')}
          </p>
          {at('attaches_to_line') && (
            <p id={`${id('attaches_to_line')}-error`} role="alert" className={fields.error}>
              {t(`errors.${at('attaches_to_line')}`, { defaultValue: t('errors.unknown') })}
            </p>
          )}
        </div>
      )}
      <div className={styles.row}>
        <InvoiceField
          id={id('line_total')}
          label={t('invoices.lineTotalLabel')}
          value={line.total}
          onChange={(value) => onChange('total', value)}
          errorCode={at('line_total')}
          hint={line.kind === 'ingredient' ? undefined : t('invoices.signedHint')}
          inputMode="decimal"
        />
        <InvoiceField
          id={id('moms_rate')}
          label={t('invoices.momsRateLabel')}
          value={line.momsRate}
          onChange={(value) => onChange('momsRate', value)}
          errorCode={at('moms_rate')}
          inputMode="decimal"
        />
      </div>
      {line.kind === 'ingredient' && (
        <InvoiceField
          id={id('pant')}
          label={t('invoices.pantLabel')}
          value={line.pant}
          onChange={(value) => onChange('pant', value)}
          errorCode={at('pant')}
          hint={t('invoices.pantHint')}
          inputMode="decimal"
        />
      )}
      <button type="button" onClick={onRemove} aria-label={t('invoices.removeLine', { n: number })}>
        {t('invoices.removeLineButton')}
      </button>
    </fieldset>
  )
}
