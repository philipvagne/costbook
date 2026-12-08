import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { ApiError } from '../api/errors'
import type { Ingredient, Units } from '../api/ingredients'
import type { useCheckInvoice, useSaveInvoice } from '../api/invoices'
import type { useSuggest } from '../api/matches'
import {
  codeAt,
  emptyHeader,
  emptyLine,
  inputId,
  problemsForForm,
  removeLine,
  toDraft,
  type HeaderValues,
  type LineKind,
  type LineValues,
} from '../lib/invoiceDraft'
import { unitAfterKindChange, type Family } from '../lib/units'
import { useGuardedSend } from '../lib/useGuardedSend'
import CheckResult from './CheckResult'
import ErrorMessage from './ErrorMessage'
import InvoiceField from './InvoiceField'
import styles from './InvoiceForm.module.css'
import InvoiceLineEditor from './InvoiceLineEditor'

type Props = {
  venueId: string
  check: ReturnType<typeof useCheckInvoice> // the page owns the requests; this form fills in
  save: ReturnType<typeof useSaveInvoice>
  suggest: ReturnType<typeof useSuggest>
  ingredients: Ingredient[]
  units: Units
  today: string
}

// A new invoice, typed by hand. The draft lives only in this component's memory (nothing is
// kept in the browser's storage), so leaving the page loses it. Every number shown after "Check"
// comes from the API; nothing is added up here.
export default function InvoiceForm({
  venueId,
  check,
  save,
  suggest,
  ingredients,
  units,
  today,
}: Props) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [header, setHeader] = useState<HeaderValues>(() => emptyHeader(today))
  const [lines, setLines] = useState<LineValues[]>([emptyLine(1)])
  const [nextKey, setNextKey] = useState(2)
  const [acknowledged, setAcknowledged] = useState(false)
  const { busy, send } = useGuardedSend()

  // The error to show is the one from whichever request was last used.
  const error = save.error ?? check.error
  const problems =
    error instanceof ApiError && error.code === 'invalid_invoice'
      ? problemsForForm(error.problems, lines)
      : []
  const otherError = error && problems.length === 0 ? error : null
  const needsTick =
    check.data?.mismatch === true ||
    (save.error instanceof ApiError && save.error.code === 'total_mismatch_not_acknowledged')

  // After a refused draft the cursor goes to the first box that is wrong. (`problems` is worked
  // out from `error`, which is a new object for every new answer: that is why only `error` is
  // listed below.)
  useEffect(() => {
    if (problems.length > 0 && !busy) {
      // If that box is not drawn (for example its line changed kind), the summary gets the cursor.
      const box = document.getElementById(inputId(problems[0]))
      ;(box ?? document.getElementById('problems-summary'))?.focus()
    }
  }, [error, busy]) // eslint-disable-line react-hooks/exhaustive-deps -- only when a new error arrives

  // Any edit makes an old check and old errors out of date.
  function edited() {
    check.reset()
    save.reset()
    setAcknowledged(false)
  }
  function editHeader(field: keyof HeaderValues, value: string) {
    if (busy) return
    setHeader({ ...header, [field]: value })
    edited()
  }
  function editLine(index: number, field: keyof LineValues, value: string) {
    if (busy) return
    const noLongerIngredient = field === 'kind' && value !== 'ingredient'
    setLines(
      lines.map((line, i) => {
        // A discount that pointed at this line must not keep pointing at a non-ingredient line.
        if (i !== index) {
          return noLongerIngredient && line.discountFor === String(index + 1)
            ? { ...line, discountFor: '' }
            : line
        }
        const changed = { ...line, [field]: value }
        // The person's own choice of kind or ingredient is final: no suggestion overwrites it.
        if (field === 'kind' || field === 'ingredientId') {
          changed.touched = true
          changed.suggested = ''
        }
        // A new ingredient brings its own kind of units: keep the unit if it still fits.
        if (field === 'ingredientId') {
          const family = ingredients.find((x) => x.id === value)?.unit_family as Family | undefined
          if (family) changed.unit = unitAfterKindChange(line.unit, family, units)
        }
        return changed
      }),
    )
    edited()
  }
  // When the person leaves a line's text box, ask what the text probably means and fill in the
  // kind (and the ingredient, if this text was confirmed before). Only a line the person has not
  // decided on yet, and only if the text is still the one we asked about when the answer comes.
  function onTextBlur(key: number, text: string) {
    const asked = text.trim()
    const line = lines.find((l) => l.key === key)
    if (asked === '' || !line || line.touched) return
    suggest
      .mutateAsync([asked])
      .then(([answer]) => {
        if (!answer) return
        setLines((current) =>
          current.map((l) => {
            if (l.key !== key || l.touched || l.text.trim() !== asked) return l
            if (answer.source === 'default') {
              // Nothing matches this text any more: take back what the OLD text suggested.
              return l.suggested === ''
                ? l
                : { ...l, kind: 'ingredient', suggested: '', ingredientId: '' }
            }
            const filled = {
              ...l,
              kind: answer.kind as LineKind,
              suggested: answer.source as 'memory' | 'words',
            }
            const known = ingredients.find((i) => i.id === answer.ingredient?.id && !i.archived)
            if (answer.kind === 'ingredient' && known) {
              filled.ingredientId = known.id
              filled.unit = unitAfterKindChange(l.unit, known.unit_family as Family, units)
            }
            return filled
          }),
        )
        edited()
      })
      .catch(() => {}) // suggestions are a help: if they fail, the person just fills in by hand
  }
  function addLine() {
    if (busy) return
    setLines([...lines, emptyLine(nextKey)])
    setNextKey(nextKey + 1)
    edited()
  }
  function dropLine(index: number) {
    if (busy) return
    setLines(removeLine(lines, index))
    edited()
  }

  const draft = toDraft(header, lines, t('invoices.pantText'))

  function onCheck(event: FormEvent) {
    event.preventDefault()
    save.reset()
    void send(
      () => check.mutateAsync(draft),
      () => document.getElementById('check-heading')?.focus(),
    )
  }
  function onSave() {
    void send(
      () => save.mutateAsync({ ...draft, acknowledge_mismatch: acknowledged }),
      (saved) => navigate(`/v/${venueId}/invoices/${saved.id}`),
    )
  }

  const at = (field: string) => codeAt(problems, null, field)
  const earlier = (index: number) =>
    lines.flatMap((line, i) => (i < index && line.kind === 'ingredient' ? [i + 1] : []))
  const activeIngredients = ingredients.filter((i) => !i.archived)

  return (
    <form onSubmit={onCheck} className={styles.form} noValidate>
      <fieldset disabled={busy} className={styles.line}>
        <legend>{t('invoices.headerLegend')}</legend>
        <InvoiceField
          id="invoice-supplier"
          label={t('invoices.supplierLabel')}
          value={header.supplier}
          onChange={(v) => editHeader('supplier', v)}
          errorCode={at('supplier_name')}
        />
        <div className={styles.row}>
          <InvoiceField
            id="invoice-number"
            label={t('invoices.numberLabel')}
            value={header.number}
            onChange={(v) => editHeader('number', v)}
            errorCode={at('invoice_number')}
            hint={t('invoices.numberHint')}
          />
          <InvoiceField
            id="invoice-date"
            label={t('invoices.dateLabel')}
            type="date"
            max={today}
            value={header.date}
            onChange={(v) => editHeader('date', v)}
            errorCode={at('invoice_date')}
          />
        </div>
        <div className={styles.row}>
          <InvoiceField
            id="invoice-total-ex-moms"
            label={t('invoices.totalExMomsLabel')}
            value={header.totalExMoms}
            onChange={(v) => editHeader('totalExMoms', v)}
            errorCode={at('total_ex_moms')}
            hint={t('invoices.totalExMomsHint')}
            inputMode="decimal"
          />
          <InvoiceField
            id="invoice-moms-total"
            label={t('invoices.momsTotalLabel')}
            value={header.momsTotal}
            onChange={(v) => editHeader('momsTotal', v)}
            errorCode={at('moms_total')}
            hint={t('invoices.optionalHint')}
            inputMode="decimal"
          />
        </div>
        <div className={styles.row}>
          <InvoiceField
            id="invoice-rounding"
            label={t('invoices.roundingLabel')}
            value={header.rounding}
            onChange={(v) => editHeader('rounding', v)}
            errorCode={at('rounding')}
            hint={t('invoices.optionalHint')}
            inputMode="decimal"
          />
          <InvoiceField
            id="invoice-total-to-pay"
            label={t('invoices.totalToPayLabel')}
            value={header.totalToPay}
            onChange={(v) => editHeader('totalToPay', v)}
            errorCode={at('total_to_pay')}
            hint={t('invoices.optionalHint')}
            inputMode="decimal"
          />
        </div>
      </fieldset>

      <h3 id="invoice-lines-heading" tabIndex={-1}>
        {t('invoices.linesHeading')}
      </h3>
      {at('lines') && (
        <p role="alert" className={styles.bad}>
          {t(`errors.${at('lines')}`, { defaultValue: t('errors.unknown') })}
        </p>
      )}
      <fieldset disabled={busy} className={styles.plainList}>
        {lines.map((line, index) => (
          <InvoiceLineEditor
            key={line.key}
            number={index + 1}
            line={line}
            ingredients={activeIngredients}
            units={units}
            earlierIngredientLines={earlier(index)}
            problems={problems}
            onChange={(field, value) => editLine(index, field, value)}
            onTextBlur={() => onTextBlur(line.key, line.text)}
            onRemove={() => dropLine(index)}
          />
        ))}
      </fieldset>
      <div className={styles.actions}>
        <button type="button" disabled={busy} onClick={addLine}>
          {t('invoices.addLine')}
        </button>
      </div>

      {problems.length > 0 && (
        <p id="problems-summary" role="alert" tabIndex={-1}>
          {t('invoices.problemsSummary')}
        </p>
      )}
      {otherError && <ErrorMessage error={otherError} />}
      {check.data && <CheckResult result={check.data} typedTotal={header.totalExMoms} />}
      {needsTick && (
        <label>
          <input
            type="checkbox"
            checked={acknowledged}
            onChange={(event) => setAcknowledged(event.target.checked)}
          />{' '}
          {t('invoices.acknowledge')}
        </label>
      )}
      <div className={styles.actions}>
        <button type="submit" disabled={busy}>
          {check.isPending ? t('invoices.checking') : t('invoices.check')}
        </button>
        <button type="button" disabled={busy} onClick={onSave}>
          {save.isPending ? t('invoices.saving') : t('invoices.save')}
        </button>
      </div>
    </form>
  )
}
