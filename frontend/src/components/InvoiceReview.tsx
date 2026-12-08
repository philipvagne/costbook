import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useBlocker, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/errors'
import type { Ingredient, Units, useCreateIngredient } from '../api/ingredients'
import type { CheckAnswer, useCheckInvoice, useSaveInvoice } from '../api/invoices'
import type { useSuggest } from '../api/matches'
import {
  activeItems,
  blockers,
  domId,
  emptyHeader,
  emptyItem,
  emptyOther,
  archivedNamed,
  ingredientNamed,
  isAutoNew,
  isCheckable,
  locate,
  markId,
  OTHER_KINDS,
  toDraft,
  withoutItem,
  type FieldRef,
  type HeaderValues,
  type ItemValues,
  type OtherKind,
  type OtherValues,
} from '../lib/invoiceReview'
import { unitAfterKindChange, type Family } from '../lib/units'
import { useGuardedSend } from '../lib/useGuardedSend'
import CheckResult from './CheckResult'
import ErrorMessage from './ErrorMessage'
import fields from './fields.module.css'
import NewIngredientInline from './NewIngredientInline'
import styles from './InvoiceReview.module.css'
import ReviewHeader from './ReviewHeader'
import ReviewItem from './ReviewItem'
import ReviewOther from './ReviewOther'

export const CHECK_DELAY_MS = 500 // the pause after the last key press before the API is asked

// A draft that is already filled in (read by the AI, M3.5), and the boxes the AI filled in. The
// manual page passes nothing and starts empty.
export type InitialDraft = {
  header: HeaderValues
  items: ItemValues[]
  others: OtherValues[]
  marks: string[] // mark ids (see markId): "h:supplier", "i:1:packs", "o:3:total" ...
  notes?: Record<number, string[]> // per item key: things the reading itself noticed (codes)
}

type Props = {
  initial?: InitialDraft
  importBatchId?: string // the upload this draft came from: sent along when the invoice is saved
  venueId: string
  check: ReturnType<typeof useCheckInvoice> // the page owns the requests; this screen fills in
  save: ReturnType<typeof useSaveInvoice>
  suggest: ReturnType<typeof useSuggest>
  createIngredient: ReturnType<typeof useCreateIngredient>
  autoAdd?: boolean // the venue's setting: new ingredients are made when the invoice is saved
  ingredients: Ingredient[]
  units: Units
  today: string
}

// What the API said about one exact draft. It is only shown while the draft still looks exactly
// like that (compared as text), so an old answer can never describe a newer draft.
type Checked = { draft: string; answer?: CheckAnswer; error?: unknown }

// A new invoice, typed by hand. The draft lives only in this component's memory (nothing is kept
// in the browser's storage). The API is asked to check it by itself a moment after the last key
// press; every number shown comes from the API, nothing is added up here.
export default function InvoiceReview({
  initial,
  importBatchId,
  venueId,
  check,
  save,
  suggest,
  createIngredient,
  autoAdd = false,
  ingredients,
  units,
  today,
}: Props) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [header, setHeader] = useState<HeaderValues>(() => initial?.header ?? emptyHeader(today))
  const [items, setItems] = useState<ItemValues[]>(() => initial?.items ?? [emptyItem(1)])
  const [others, setOthers] = useState<OtherValues[]>(() => initial?.others ?? [])
  const [nextKey, setNextKey] = useState(
    () =>
      Math.max(
        1,
        ...(initial?.items ?? []).map((i) => i.key),
        ...(initial?.others ?? []).map((o) => o.key),
      ) + 1,
  )
  const [acknowledged, setAcknowledged] = useState(false)
  // Boxes the person has left. For a draft from the AI, every box the AI left blank (or could
  // not match to an ingredient) counts as left from the start, so it is framed red at once.
  const [visited, setVisited] = useState<Set<string>>(() =>
    initial
      ? new Set([
          ...blockers(initial.header, initial, ingredients, autoAdd)
            .filter((stop) => stop.code !== 'noLines')
            .map((stop) => markId(stop.ref)),
          // A name the AI suggested for a NEW ingredient is shown at once (quick-add, or the
          // note "made when you save"), not only after the person has been in the box.
          ...initial.items
            .filter(
              (item) =>
                item.ingredientText.trim() !== '' &&
                !ingredientNamed(item.ingredientText, ingredients),
            )
            .map((item) => `i:${item.key}:ingredient`),
        ])
      : new Set(),
  )
  const [marks, setMarks] = useState<Set<string>>(() => new Set(initial?.marks)) // AI values not yet checked
  const [triedSave, setTriedSave] = useState(false)
  const [checked, setChecked] = useState<Checked | null>(null)
  const { busy, send } = useGuardedSend()
  const [startedAs] = useState(() => JSON.stringify({ header, items, others })) // to tell if anything changed
  const [saved, setSaved] = useState(false)
  const savedNow = useRef(false) // the same fact for the leave guard, which must see it at once
  const newest = useRef(0) // the number of the newest check; an older answer is thrown away

  const rows = { items, others }
  const activeIngredients = ingredients.filter((i) => !i.archived)
  const draft = toDraft(header, rows, ingredients, t('invoices.pantText'), autoAdd)
  const draftText = JSON.stringify(draft)
  const checkable = isCheckable(header, rows, ingredients, autoAdd)
  const stops = blockers(header, rows, ingredients, autoAdd)

  // Ask the API to check the draft once it is complete and the person has paused typing.
  useEffect(() => {
    if (!checkable) return
    const mine = ++newest.current
    const timer = setTimeout(() => {
      check
        .mutateAsync(draft)
        .then((answer) => mine === newest.current && setChecked({ draft: draftText, answer }))
        .catch(
          (error: unknown) => mine === newest.current && setChecked({ draft: draftText, error }),
        )
    }, CHECK_DELAY_MS)
    return () => {
      clearTimeout(timer)
      // eslint-disable-next-line react-hooks/exhaustive-deps -- a plain counter, not a page element
      newest.current++ // an answer to this draft that arrives later is stale
    }
  }, [draftText, checkable]) // eslint-disable-line react-hooks/exhaustive-deps -- `draft` follows draftText

  const current = checked?.draft === draftText ? checked : null
  const checkError = current?.error
  const answer = current?.answer

  // Problems the API named, as the box each belongs to. Only the newest request's error counts.
  const failure = save.error ?? checkError
  const apiProblems = new Map<string, { ref: FieldRef; code: string }>()
  if (failure instanceof ApiError && failure.code === 'invalid_invoice') {
    for (const problem of failure.problems) {
      const ref = locate(problem, rows)
      if (ref && !apiProblems.has(markId(ref)))
        apiProblems.set(markId(ref), { ref, code: problem.code })
    }
  }
  // "Too many new ingredients" belongs to the whole invoice, not to a box.
  const tooMany =
    failure instanceof ApiError &&
    failure.problems.some((problem) => problem.code === 'too_many_new_ingredients')
  const otherError = failure && apiProblems.size === 0 && !tooMany ? failure : null
  const needsTick =
    answer?.mismatch === true ||
    (save.error instanceof ApiError && save.error.code === 'total_mismatch_not_acknowledged')

  // What is missing locally (a text that matches no ingredient, a blank amount ...).
  const localProblems = new Map<string, string>()
  for (const stop of stops) {
    const code = stop.code === 'ingredient' ? 'pick_ingredient' : 'fill_in'
    if (stop.code !== 'noLines' && !localProblems.has(markId(stop.ref))) {
      localProblems.set(markId(stop.ref), code)
    }
  }

  // A box shows its problem only after the person has left it, or after Save was tried.
  function errorOf(ref: FieldRef) {
    const id = markId(ref)
    if (!triedSave && !visited.has(id)) return undefined
    return apiProblems.get(id)?.code ?? localProblems.get(id)
  }
  function leave(ref: FieldRef) {
    setVisited((was) => (was.has(markId(ref)) ? was : new Set(was).add(markId(ref))))
  }

  // After a refused save the cursor goes to the first box that is wrong.
  useEffect(() => {
    if (save.error && apiProblems.size > 0 && !busy) {
      const [firstProblem] = apiProblems.values()
      const box = document.getElementById(domId(firstProblem.ref))
      ;(box ?? document.getElementById('problems-summary'))?.focus()
    }
  }, [save.error]) // eslint-disable-line react-hooks/exhaustive-deps -- only when a new error arrives

  // The person touched a box (or said they checked it): its AI mark goes away.
  function unmark(...ids: string[]) {
    setMarks((was) => {
      if (!ids.some((id) => was.has(id))) return was
      const next = new Set(was)
      ids.forEach((id) => next.delete(id))
      return next
    })
  }
  function unmarkRow(prefix: string) {
    setMarks((was) => new Set([...was].filter((id) => !id.startsWith(prefix))))
  }
  const aiOf = (ref: FieldRef) => marks.has(markId(ref))

  // Any edit makes an old refusal out of date.
  function edited() {
    save.reset()
    setAcknowledged(false)
  }
  function editHeader(field: keyof HeaderValues, value: string) {
    if (busy) return
    setHeader({ ...header, [field]: value })
    unmark(`h:${field}`)
    edited()
  }
  function editItem(key: number, field: keyof ItemValues, value: string) {
    if (busy) return
    setItems(
      items.map((item) => {
        if (item.key !== key) return item
        const changed = { ...item, [field]: value }
        unmark(`i:${key}:${field === 'ingredientText' ? 'ingredient' : field}`)
        // Still typing the ingredient: no message and no quick-add until the box is left again.
        if (field === 'ingredientText') {
          setVisited((was) => {
            const next = new Set(was)
            next.delete(`i:${key}:ingredient`)
            return next
          })
        }
        // A new ingredient brings its own kind of units: keep the unit if it still fits.
        if (field === 'ingredientText') {
          const family = ingredientNamed(value, ingredients)?.unit_family as Family | undefined
          if (family) changed.unit = unitAfterKindChange(item.unit, family, units)
          unmark(`i:${key}:unit`)
        }
        return changed
      }),
    )
    edited()
  }
  function editOther(key: number, field: keyof OtherValues, value: string) {
    if (busy) return
    setOthers(
      others.map((other) => {
        if (other.key !== key) return other
        const changed = { ...other, [field]: value }
        unmark(`o:${key}:${field}`)
        // The person's own choice of kind is final: no suggestion overwrites it.
        if (field === 'kind') {
          changed.kindTouched = true
          changed.suggested = ''
        }
        return changed
      }),
    )
    edited()
  }
  // When the person leaves an other line's text box, ask what the text probably means and fill
  // in the kind. Only if they have not chosen it themselves, and only if the text is still the
  // one we asked about when the answer comes.
  function suggestKind(key: number, text: string) {
    const asked = text.trim()
    const row = others.find((o) => o.key === key)
    if (asked === '' || !row || row.kindTouched) return
    suggest
      .mutateAsync([asked])
      .then(([result]) => {
        if (!result) return
        setOthers((now) =>
          now.map((o) => {
            if (o.key !== key || o.kindTouched || o.text.trim() !== asked) return o
            const kind = result.kind as string
            if (result.source === 'default' || !(OTHER_KINDS as readonly string[]).includes(kind)) {
              // Nothing matches this text any more: take back what the OLD text suggested.
              return o.suggested === '' ? o : { ...o, kind: 'other', suggested: '' }
            }
            return { ...o, kind: kind as OtherKind, suggested: result.source as 'memory' | 'words' }
          }),
        )
        edited()
      })
      .catch(() => {}) // suggestions are a help: if they fail, the person just fills in by hand
  }
  // The same help for an ingredient line: if the person typed the invoice's own text for it and
  // no ingredient is chosen yet, a remembered text fills in the ingredient (and a unit that fits).
  function suggestIngredient(key: number, text: string) {
    const asked = text.trim()
    const row = items.find((i) => i.key === key)
    if (asked === '' || !row || row.ingredientText.trim() !== '') return
    suggest
      .mutateAsync([asked])
      .then(([result]) => {
        const known = activeIngredients.find((i) => i.id === result?.ingredient?.id)
        if (!known || result?.kind !== 'ingredient') return
        setItems((now) =>
          now.map((i) =>
            i.key !== key || i.ingredientText.trim() !== '' || i.text.trim() !== asked
              ? i
              : {
                  ...i,
                  ingredientText: known.name,
                  unit: unitAfterKindChange(i.unit, known.unit_family as Family, units),
                },
          ),
        )
        edited()
      })
      .catch(() => {}) // a help only
  }
  function addItem() {
    if (busy) return
    setItems([...items, emptyItem(nextKey)])
    setNextKey(nextKey + 1)
    edited()
  }
  function addOther() {
    if (busy) return
    setOthers([...others, emptyOther(nextKey)])
    setNextKey(nextKey + 1)
    edited()
  }
  function dropItem(key: number) {
    if (busy) return
    const kept = withoutItem(rows, key)
    setItems(kept.items)
    setOthers(kept.others)
    edited()
  }
  function dropOther(key: number) {
    if (busy) return
    setOthers(others.filter((o) => o.key !== key))
    edited()
  }

  // Save is off until nothing is missing, and the reason is written out in plain words.
  const tickMissing = needsTick && !acknowledged
  const first = stops[0]
  const reason = first
    ? t(`invoices.review.blocker.${first.code}`, { n: first.n })
    : tickMissing
      ? t('invoices.review.blocker.mismatch')
      : null

  function showMe() {
    setTriedSave(true)
    const box = first ? document.getElementById(domId(first.ref)) : null
    box?.focus()
  }
  function onSave() {
    setTriedSave(true)
    if (stops.length > 0 || tickMissing) return
    void send(
      () =>
        save.mutateAsync({
          ...draft,
          acknowledge_mismatch: acknowledged,
          ...(importBatchId ? { import_batch_id: importBatchId } : {}),
        }),
      (result) => {
        savedNow.current = true // the invoice is safe now: leaving needs no question
        setSaved(true)
        navigate(`/v/${venueId}/invoices/${result.id}`)
      },
    )
  }

  // Leaving with an unsaved draft (a link, the back button, closing the tab) asks first. A draft
  // that came from the AI counts as unsaved work from the start, even before it is touched.
  const unsaved =
    !saved && (initial !== undefined || JSON.stringify({ header, items, others }) !== startedAs)
  const unsavedNow = useRef(false)
  useEffect(() => {
    unsavedNow.current = unsaved
  })
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      !savedNow.current && unsavedNow.current && currentLocation.pathname !== nextLocation.pathname,
  )
  useEffect(() => {
    if (!unsaved) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault() // the browser then shows its own "leave this page?" question
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [unsaved])
  const stayButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (blocker.state === 'blocked') stayButton.current?.focus()
  }, [blocker.state])

  const listId = 'ingredient-names'

  // Under an ingredient box that was left with a name that matches nothing: offer to create it,
  // or (if an archived ingredient has that name) say so instead of making a second one.
  function quickAdd(item: ItemValues) {
    const text = item.ingredientText.trim()
    if (text === '' || !visited.has(`i:${item.key}:ingredient`)) return null
    if (ingredientNamed(text, ingredients)) return null
    const willBeMade = isAutoNew(item, ingredients, autoAdd)
    const archived = archivedNamed(text, ingredients)
    if (archived) {
      return <p role="status">{t('invoices.review.quick.archived', { name: archived.name })}</p>
    }
    // With the setting on the line is made when the invoice is saved, so no button is needed.
    if (willBeMade) return <p role="status">{t('invoices.review.autoNote', { name: text })}</p>
    return (
      <>
        <NewIngredientInline
          key={text}
          suggestedName={text}
          unit={item.unit}
          units={units}
          create={createIngredient}
          onCreated={(made) => {
            // The line takes the name as the ingredient has it (the person may have edited it).
            // Other lines typed with the same name link up by themselves: they match it now.
            setItems((now) =>
              now.map((i) => (i.key === item.key ? { ...i, ingredientText: made.name } : i)),
            )
            edited()
          }}
        />
      </>
    )
  }
  const used = activeItems(items)

  return (
    <form
      // Enter in a text box must never save: only the Save button does. (The Save button is
      // type="button", so the browser has no "submit button" to press for the person.)
      onSubmit={(event) => event.preventDefault()}
      className={styles.form}
      noValidate
    >
      <datalist id={listId}>
        {activeIngredients.map((i) => (
          <option key={i.id} value={i.name} />
        ))}
      </datalist>
      <fieldset disabled={busy} className={styles.bare}>
        <ReviewHeader
          header={header}
          today={today}
          errorOf={errorOf}
          aiOf={aiOf}
          onChange={editHeader}
          onLeave={leave}
        />
        <h3 id="invoice-lines-heading" tabIndex={-1}>
          {t('invoices.linesHeading')}
        </h3>
        {marks.size > 0 && (
          <div className={styles.actions}>
            <p>{t('invoices.review.ai.explain')}</p>
            <button type="button" onClick={() => setMarks(new Set())}>
              {t('invoices.review.ai.allOk')}
            </button>
          </div>
        )}
        {items.map((item, index) => (
          <ReviewItem
            key={item.key}
            number={index + 1}
            item={item}
            ingredients={activeIngredients}
            units={units}
            listId={listId}
            belowIngredient={
              <>
                {quickAdd(item)}
                {(initial?.notes?.[item.key] ?? []).map((code) => (
                  <p key={code} role="note" className={fields.hint}>
                    {t(`invoices.review.notes.${code}`)}
                  </p>
                ))}
              </>
            }
            errorOf={errorOf}
            aiOf={aiOf}
            onChecked={() => unmarkRow(`i:${item.key}:`)}
            onChange={(field, value) => editItem(item.key, field, value)}
            onLeave={leave}
            onTextLeave={() => suggestIngredient(item.key, item.text)}
            onRemove={() => dropItem(item.key)}
          />
        ))}
        <div className={styles.actions}>
          <button type="button" onClick={addItem}>
            {t('invoices.addLine')}
          </button>
        </div>

        <section className={styles.others} aria-labelledby="others-heading">
          <h3 id="others-heading">{t('invoices.review.othersTitle')}</h3>
          {others.length === 0 && <p>{t('invoices.review.othersEmpty')}</p>}
          {others.map((other, index) => (
            <ReviewOther
              key={other.key}
              number={index + 1}
              other={other}
              items={used}
              errorOf={errorOf}
              aiOf={aiOf}
              onChecked={() => unmarkRow(`o:${other.key}:`)}
              onChange={(field, value) => editOther(other.key, field, value)}
              onTextLeave={() => suggestKind(other.key, other.text)}
              onLeave={leave}
              onRemove={() => dropOther(other.key)}
            />
          ))}
          <div className={styles.actions}>
            <button type="button" onClick={addOther}>
              {t('invoices.review.addOther')}
            </button>
          </div>
        </section>
      </fieldset>

      {save.error && apiProblems.size > 0 && (
        <p id="problems-summary" role="alert" tabIndex={-1}>
          {t('invoices.problemsSummary')}
        </p>
      )}
      {tooMany && (
        <p role="alert" className={styles.bad}>
          {t('invoices.review.tooMany')}
        </p>
      )}
      {otherError && <ErrorMessage error={otherError} />}
      {answer && answer.will_create.length > 0 && (
        <section aria-labelledby="will-create-title">
          <h3 id="will-create-title">{t('invoices.review.willCreateTitle')}</h3>
          <ul className={styles.plainList}>
            {answer.will_create.map((made) => (
              <li key={made.name}>
                {t('invoices.review.willCreateLine', {
                  name: made.name,
                  kind: t(`ingredients.kind.${made.unit_family}`),
                  lines: made.lines.join(', '),
                })}
              </li>
            ))}
          </ul>
        </section>
      )}
      {answer ? (
        <CheckResult result={answer} />
      ) : (
        <p role="status">{checkable ? t('invoices.checking') : t('invoices.review.waiting')}</p>
      )}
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
      {blocker.state === 'blocked' && (
        <div
          role="alertdialog"
          aria-labelledby="leave-title"
          className={styles.dialog}
          onKeyDown={(event) => event.key === 'Escape' && blocker.reset()}
        >
          <p id="leave-title">{t('invoices.review.leave.ask')}</p>
          <div className={styles.actions}>
            <button type="button" ref={stayButton} onClick={() => blocker.reset()}>
              {t('invoices.review.leave.stay')}
            </button>
            <button type="button" onClick={() => blocker.proceed()}>
              {t('invoices.review.leave.go')}
            </button>
          </div>
        </div>
      )}
      <div className={styles.bar}>
        {reason && (
          <p id="save-reason">
            {t('invoices.review.cannotSave')} {reason}{' '}
            {first && (
              <button type="button" onClick={showMe}>
                {t('invoices.review.showMe')}
              </button>
            )}
          </p>
        )}
        <div className={styles.actions}>
          <button
            type="button"
            onClick={onSave}
            disabled={busy || reason !== null}
            aria-describedby={reason ? 'save-reason' : undefined}
          >
            {save.isPending ? t('invoices.saving') : t('invoices.save')}
          </button>
        </div>
      </div>
    </form>
  )
}
