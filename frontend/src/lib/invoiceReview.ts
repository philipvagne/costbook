import type { Problem } from '../api/errors'
import type { Ingredient } from '../api/ingredients'
import type { InvoiceDraft, LineDraft } from '../api/invoices'
import { tidyAmount } from './amounts'

// The review screen keeps two lists: "items" (ingredient lines, the few boxes the person really
// has to fill in) and "other lines" (pant, freight, discount, other: shown compactly and not
// counted in any ingredient's price). Everything is text exactly as typed; the API does all the
// maths. This file holds the pure rules, so they can be tested without drawing anything.

// What the person typed in the top of the invoice, as text.
export type HeaderValues = {
  supplier: string
  number: string
  date: string
  totalExMoms: string // may stay blank: the API then uses the lines' sum and compares nothing
  momsTotal: string
  rounding: string
  totalToPay: string
}

export function emptyHeader(today: string): HeaderValues {
  return {
    supplier: '',
    number: '',
    date: today,
    totalExMoms: '',
    momsTotal: '',
    rounding: '',
    totalToPay: '',
  }
}

export const OTHER_KINDS = ['pant', 'freight', 'discount', 'other'] as const
export type OtherKind = (typeof OTHER_KINDS)[number]

export type ItemValues = {
  key: number // only so React can tell rows apart; never sent
  ingredientText: string // what is in the ingredient box (matched against the venue's names)
  text: string // the text on the invoice; empty = use the ingredient's name
  packs: string
  size: string
  unit: string
  total: string
  momsRate: string
  pant: string // pant that belongs to this item (kr), or empty
}

export type OtherValues = {
  key: number
  kind: OtherKind
  text: string
  total: string
  attachesTo: string // the KEY of the item a pant or discount belongs to, or empty
  kindTouched: boolean // the person chose the kind: suggestions leave it alone
  suggested: '' | 'memory' | 'words'
}

export function emptyItem(key: number): ItemValues {
  return {
    key,
    ingredientText: '',
    text: '',
    packs: '',
    size: '',
    unit: 'cl',
    total: '',
    momsRate: '',
    pant: '',
  }
}

export function emptyOther(key: number): OtherValues {
  return {
    key,
    kind: 'other',
    text: '',
    total: '',
    attachesTo: '',
    kindTouched: false,
    suggested: '',
  }
}

// A row nobody has started on is ignored (the empty row at the end of the table).
export function itemIsEmpty(item: ItemValues): boolean {
  return [
    item.ingredientText,
    item.text,
    item.packs,
    item.size,
    item.total,
    item.momsRate,
    item.pant,
  ].every((value) => value.trim() === '')
}
export function otherIsEmpty(other: OtherValues): boolean {
  return other.text.trim() === '' && other.total.trim() === ''
}
export const activeItems = (items: ItemValues[]) => items.filter((item) => !itemIsEmpty(item))
export const activeOthers = (others: OtherValues[]) =>
  others.filter((other) => !otherIsEmpty(other))

// What "the same name" means: the same rule as the API's name_key (Unicode NFC, extra spaces
// dropped, capital letters ignored), so å/ä/ö and double spaces never cause a miss here that
// the API would not make. (Not identical to Python's casefold for rare letters such as the
// Greek final sigma; the worst case is a create button the API answers with "already exists".)
export function nameKey(text: string): string {
  const cleaned = text.normalize('NFC').split(/\s+/).filter(Boolean).join(' ')
  return cleaned.toLowerCase().replace(/ß/g, 'ss').normalize('NFC')
}

// The venue's ACTIVE ingredient whose name is what was typed, if there is one.
export function ingredientNamed(text: string, ingredients: Ingredient[]): Ingredient | undefined {
  const wanted = nameKey(text)
  if (wanted === '') return undefined
  return ingredients.find((i) => !i.archived && nameKey(i.name) === wanted)
}

// An ARCHIVED ingredient with that name: the person must not create a second one.
export function archivedNamed(text: string, ingredients: Ingredient[]): Ingredient | undefined {
  const wanted = nameKey(text)
  if (wanted === '') return undefined
  return ingredients.find((i) => i.archived && nameKey(i.name) === wanted)
}

// --- Where a value lives: one place to name a box -------------------------------------------

export type Group = 'header' | 'item' | 'other'
export type FieldRef = { group: Group; key: number; field: string }

// The id of the box in the page (also what the cursor is sent to) and the key of its AI mark.
export function domId(ref: FieldRef): string {
  return ref.group === 'header' ? `invoice-${ref.field}` : `${ref.group}-${ref.key}-${ref.field}`
}
export function markId(ref: FieldRef): string {
  return ref.group === 'header' ? `h:${ref.field}` : `${ref.group[0]}:${ref.key}:${ref.field}`
}
export const refKey = markId // the same text also names "has the person left this box?"

// The API's field names, as the screen's field names.
const ITEM_FIELD: Record<string, string> = {
  ingredient_id: 'ingredient',
  new_ingredient_name: 'ingredient',
  text: 'text',
  packs: 'packs',
  pack_size: 'size',
  pack_unit: 'unit',
  line_total: 'total',
  moms_rate: 'momsRate',
}
const OTHER_FIELD: Record<string, string> = {
  text: 'text',
  line_total: 'total',
  kind: 'kind',
  attaches_to_line: 'attachesTo',
}
const HEADER_FIELD: Record<string, string> = {
  supplier_name: 'supplier',
  invoice_number: 'number',
  invoice_date: 'date',
  total_ex_moms: 'totalExMoms',
  moms_total: 'momsTotal',
  rounding: 'rounding',
  total_to_pay: 'totalToPay',
  lines: 'supplier', // "no lines": the cursor goes to the top
}

// With the venue's setting "add new ingredients automatically" on, an ingredient line whose
// typed name matches nothing (and is not the name of an archived ingredient) is saved as a NEW
// ingredient: it is sent with its name instead of an ingredient id.
export function isAutoNew(item: ItemValues, ingredients: Ingredient[], autoAdd: boolean): boolean {
  const text = item.ingredientText.trim()
  return (
    autoAdd &&
    text !== '' &&
    !ingredientNamed(text, ingredients) &&
    !archivedNamed(text, ingredients)
  )
}

// --- What is sent ----------------------------------------------------------------------------

type Rows = { items: ItemValues[]; others: OtherValues[] }

// The request body for "check" and "save". The numbers of the lines are: the items (1, 2, ...),
// then the other lines, then one attached pant line per item that has a pant amount.
export function toDraft(
  header: HeaderValues,
  rows: Rows,
  ingredients: Ingredient[],
  pantText: string,
  autoAdd = false,
): InvoiceDraft {
  const items = activeItems(rows.items)
  const others = activeOthers(rows.others)
  const numberOfItem = (key: string) => {
    const index = items.findIndex((item) => String(item.key) === key)
    return index === -1 ? null : index + 1
  }
  const itemLines: LineDraft[] = items.map((item) => {
    const ingredient = ingredientNamed(item.ingredientText, ingredients)
    const line: LineDraft = {
      kind: 'ingredient',
      text: item.text.trim() || ingredient?.name || item.ingredientText.trim(),
      line_total: tidyAmount(item.total),
      ingredient_id: ingredient?.id ?? null,
      packs: tidyAmount(item.packs),
      pack_size: tidyAmount(item.size),
      pack_unit: item.unit,
    }
    if (item.momsRate.trim() !== '') line.moms_rate = tidyAmount(item.momsRate)
    if (isAutoNew(item, ingredients, autoAdd)) line.new_ingredient_name = item.ingredientText.trim()
    return line
  })
  const otherLines: LineDraft[] = others.map((other) => {
    const line: LineDraft = {
      kind: other.kind,
      text: other.text.trim(),
      line_total: tidyAmount(other.total),
    }
    const target =
      other.kind === 'pant' || other.kind === 'discount' ? numberOfItem(other.attachesTo) : null
    if (target !== null) line.attaches_to_line = target
    return line
  })
  const pantLines: LineDraft[] = items.flatMap((item, index) =>
    item.pant.trim() === ''
      ? []
      : [
          {
            kind: 'pant' as const,
            text: `${pantText} ${itemLines[index].text}`.trim().slice(0, 200).trim(),
            line_total: tidyAmount(item.pant),
            attaches_to_line: index + 1,
          },
        ],
  )
  const optional = (text: string) => (tidyAmount(text) === '' ? null : tidyAmount(text))
  const draft: InvoiceDraft = {
    supplier_name: header.supplier.trim(),
    invoice_number: header.number.trim() === '' ? null : header.number.trim(),
    invoice_date: header.date,
    moms_total: optional(header.momsTotal),
    rounding: optional(header.rounding),
    total_to_pay: optional(header.totalToPay),
    lines: [...itemLines, ...otherLines, ...pantLines],
  }
  // A blank total is not sent: the API then uses the lines' sum and compares nothing.
  if (header.totalExMoms.trim() !== '') draft.total_ex_moms = tidyAmount(header.totalExMoms)
  return draft
}

// A problem from the API (line numbers as sent), as the box on the screen it belongs to.
export function locate(problem: Problem, rows: Rows): FieldRef | null {
  if (problem.line === null) {
    const field = HEADER_FIELD[problem.field]
    return field ? { group: 'header', key: 0, field } : null
  }
  const items = activeItems(rows.items)
  const others = activeOthers(rows.others)
  const n = problem.line
  if (n <= items.length) {
    const field = ITEM_FIELD[problem.field]
    return field ? { group: 'item', key: items[n - 1].key, field } : null
  }
  if (n <= items.length + others.length) {
    const field = OTHER_FIELD[problem.field]
    return field ? { group: 'other', key: others[n - items.length - 1].key, field } : null
  }
  // One of the pant lines added from an item's own pant box.
  const owners = items.filter((item) => item.pant.trim() !== '')
  const owner = owners[n - items.length - others.length - 1]
  return owner ? { group: 'item', key: owner.key, field: 'pant' } : null
}

// --- What stops Save, in plain words --------------------------------------------------------

export type Blocker = {
  code:
    | 'supplier'
    | 'noLines'
    | 'ingredient'
    | 'packs'
    | 'size'
    | 'unit'
    | 'total'
    | 'otherText'
    | 'otherTotal'
  ref: FieldRef
  n: number // the row number to name in the sentence (0 for the header)
}

export function blockers(
  header: HeaderValues,
  rows: Rows,
  ingredients: Ingredient[],
  autoAdd = false,
): Blocker[] {
  const found: Blocker[] = []
  if (header.supplier.trim() === '') {
    found.push({ code: 'supplier', ref: { group: 'header', key: 0, field: 'supplier' }, n: 0 })
  }
  const items = activeItems(rows.items)
  const others = activeOthers(rows.others)
  if (items.length + others.length === 0) {
    found.push({ code: 'noLines', ref: { group: 'header', key: 0, field: 'supplier' }, n: 0 })
  }
  items.forEach((item, index) => {
    const at = (field: string): FieldRef => ({ group: 'item', key: item.key, field })
    const n = index + 1
    if (
      !ingredientNamed(item.ingredientText, ingredients) &&
      !isAutoNew(item, ingredients, autoAdd)
    ) {
      found.push({ code: 'ingredient', ref: at('ingredient'), n })
    }
    if (item.packs.trim() === '') found.push({ code: 'packs', ref: at('packs'), n })
    if (item.size.trim() === '') found.push({ code: 'size', ref: at('size'), n })
    if (item.unit.trim() === '') found.push({ code: 'unit', ref: at('unit'), n })
    if (item.total.trim() === '') found.push({ code: 'total', ref: at('total'), n })
  })
  others.forEach((other, index) => {
    const at = (field: string): FieldRef => ({ group: 'other', key: other.key, field })
    if (other.text.trim() === '') found.push({ code: 'otherText', ref: at('text'), n: index + 1 })
    if (other.total.trim() === '')
      found.push({ code: 'otherTotal', ref: at('total'), n: index + 1 })
  })
  return found
}

// Is the draft complete enough to be worth asking the API about (the automatic check)? A row that
// is still being filled in must not make the API answer with problems nobody asked for.
export function isCheckable(
  header: HeaderValues,
  rows: Rows,
  ingredients: Ingredient[],
  autoAdd = false,
): boolean {
  const items = activeItems(rows.items)
  const others = activeOthers(rows.others)
  return (
    items.length + others.length > 0 && blockers(header, rows, ingredients, autoAdd).length === 0
  )
}

// A removed item shifts nothing (items are found by key), but a pant or discount that belonged to
// it must not keep pointing at it.
export function withoutItem(rows: Rows, key: number): Rows {
  return {
    items: rows.items.filter((item) => item.key !== key),
    others: rows.others.map((other) =>
      other.attachesTo === String(key) ? { ...other, attachesTo: '' } : other,
    ),
  }
}
