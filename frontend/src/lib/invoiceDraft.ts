import type { Problem } from '../api/errors'
import type { InvoiceDraft, LineDraft } from '../api/invoices'
import { tidyAmount } from './amounts'

// What the person has typed, exactly as text. Nothing here is a number: the API reads the text
// and does all the maths (sums, differences, prices per litre).
export type HeaderValues = {
  supplier: string
  number: string
  date: string
  totalExMoms: string
  momsTotal: string
  rounding: string
  totalToPay: string
}

export const LINE_KINDS = ['ingredient', 'pant', 'freight', 'discount', 'other'] as const
export type LineKind = (typeof LINE_KINDS)[number]

export type LineValues = {
  key: number // only so React can tell lines apart when one is removed; never sent
  kind: LineKind
  text: string
  ingredientId: string
  packs: string
  size: string
  unit: string
  total: string
  momsRate: string
  discountFor: string // the number (1, 2, ...) of the ingredient line a discount belongs to
  pant: string // an ingredient line only: the pant that belongs to it (kr), or empty
  touched: boolean // the person chose the kind or the ingredient: suggestions leave it alone
  suggested: '' | 'memory' | 'words' // where the kind (and ingredient) came from, if suggested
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

export function emptyLine(key: number, kind: LineKind = 'ingredient'): LineValues {
  return {
    key,
    kind,
    text: '',
    ingredientId: '',
    packs: '',
    size: '',
    unit: 'cl',
    total: '',
    momsRate: '',
    discountFor: '',
    pant: '',
    touched: false,
    suggested: '',
  }
}

// A box left empty is "not given" (null), never a guess.
const optional = (text: string) => (tidyAmount(text) === '' ? null : tidyAmount(text))

function lineToDraft(line: LineValues): LineDraft {
  const draft: LineDraft = {
    kind: line.kind,
    text: line.text.trim(),
    line_total: tidyAmount(line.total),
  }
  if (line.momsRate.trim() !== '') draft.moms_rate = tidyAmount(line.momsRate)
  if (line.kind === 'ingredient') {
    draft.ingredient_id = line.ingredientId || null
    draft.packs = tidyAmount(line.packs)
    draft.pack_size = tidyAmount(line.size)
    draft.pack_unit = line.unit
  }
  if (line.kind === 'discount' && line.discountFor !== '') {
    draft.attaches_to_line = Number(line.discountFor) // a line NUMBER, not money
  }
  return draft
}

// A pant amount typed on an ingredient line becomes a pant line of its own, attached to that
// line. These extra lines go AFTER all the typed lines, so the numbers of the typed lines (which
// the API's answers and problems use) do not move.
function attachedPants(lines: LineValues[], pantText: string): LineDraft[] {
  return lines.flatMap((line, index) =>
    line.kind === 'ingredient' && line.pant.trim() !== ''
      ? [
          {
            kind: 'pant' as const,
            text: `${pantText} ${line.text.trim()}`.trim().slice(0, 200).trim(),
            line_total: tidyAmount(line.pant),
            attaches_to_line: index + 1,
          },
        ]
      : [],
  )
}

// The form lines that have an attached pant, in the order attachedPants() sends them.
function linesWithPant(lines: LineValues[]): number[] {
  return lines.flatMap((line, i) =>
    line.kind === 'ingredient' && line.pant.trim() !== '' ? [i + 1] : [],
  )
}

// A problem on one of the extra pant lines belongs to the "pant" box of the line it hangs on.
export function problemsForForm(problems: Problem[], lines: LineValues[]): Problem[] {
  const owners = linesWithPant(lines)
  return problems.map((problem) => {
    if (problem.line === null || problem.line <= lines.length) return problem
    const owner = owners[problem.line - lines.length - 1]
    return owner === undefined ? problem : { ...problem, line: owner, field: 'pant' }
  })
}

// The request body for "check" and "save". Only tidies text; the API is the judge.
export function toDraft(header: HeaderValues, lines: LineValues[], pantText: string): InvoiceDraft {
  return {
    supplier_name: header.supplier.trim(),
    invoice_number: header.number.trim() === '' ? null : header.number.trim(),
    invoice_date: header.date,
    total_ex_moms: tidyAmount(header.totalExMoms),
    moms_total: optional(header.momsTotal),
    rounding: optional(header.rounding),
    total_to_pay: optional(header.totalToPay),
    lines: [...lines.map(lineToDraft), ...attachedPants(lines, pantText)],
  }
}

// The fields the API names in a problem, as the DOM ids the form gives its boxes.
export const HEADER_IDS: Record<string, string> = {
  supplier_name: 'invoice-supplier',
  invoice_number: 'invoice-number',
  invoice_date: 'invoice-date',
  total_ex_moms: 'invoice-total-ex-moms',
  moms_total: 'invoice-moms-total',
  rounding: 'invoice-rounding',
  total_to_pay: 'invoice-total-to-pay',
  lines: 'invoice-lines-heading',
}

export function inputId(problem: Problem): string {
  return problem.line === null
    ? (HEADER_IDS[problem.field] ?? 'invoice-supplier')
    : `line-${problem.line}-${problem.field}`
}

// The code the API gave for one box (header: line null), or undefined.
export function codeAt(problems: Problem[], line: number | null, field: string) {
  return problems.find((p) => p.line === line && p.field === field)?.code
}

// A removed line shifts the numbers of the ones after it, so a discount that pointed at a later
// line points one less; one that pointed at the removed line points at nothing.
export function removeLine(lines: LineValues[], index: number): LineValues[] {
  const removed = index + 1
  return lines
    .filter((_, i) => i !== index)
    .map((line) => {
      const target = Number(line.discountFor)
      if (line.discountFor === '' || target < removed) return line
      return { ...line, discountFor: target === removed ? '' : String(target - 1) }
    })
}
