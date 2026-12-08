import type { UploadedDraft } from '../api/imports'
import type { InitialDraft } from '../components/InvoiceReview'
import {
  emptyItem,
  emptyOther,
  OTHER_KINDS,
  type HeaderValues,
  type ItemValues,
  type OtherKind,
  type OtherValues,
} from './invoiceReview'

// Turns what the API read from a document into the boxes of the review screen. Pure: no
// requests, no maths. Every value the AI filled in gets a mark ("read by AI, please check");
// a value it left blank stays blank and gets no mark. Nothing is guessed here.
export function toInitialDraft(draft: UploadedDraft): InitialDraft {
  const marks: string[] = []
  const notes: Record<number, string[]> = {}

  const header: HeaderValues = {
    supplier: draft.supplier_name ?? '',
    number: draft.invoice_number ?? '',
    date: draft.invoice_date ?? '',
    totalExMoms: draft.total_ex_moms ?? '',
    momsTotal: draft.moms_total ?? '',
    rounding: draft.rounding ?? '',
    totalToPay: draft.total_to_pay ?? '',
  }
  for (const field of Object.keys(header) as (keyof HeaderValues)[]) {
    if (header[field] !== '') marks.push(`h:${field}`)
  }

  // One running number for both kinds of row; a pant or discount points at its product's key.
  const keyOfLine = new Map<number, number>() // draft line number -> item key
  draft.lines.forEach((line, index) => {
    if (line.kind === 'ingredient') keyOfLine.set(index + 1, index + 1)
  })

  const items: ItemValues[] = []
  const others: OtherValues[] = []
  draft.lines.forEach((line, index) => {
    const key = index + 1
    if (line.kind === 'ingredient') {
      const item: ItemValues = {
        ...emptyItem(key),
        ingredientText: line.ingredient?.name ?? line.suggested_name ?? '',
        text: line.text,
        packs: line.packs ?? '',
        size: line.pack_size ?? '',
        unit: line.pack_unit ?? '',
        total: line.line_total ?? '',
        momsRate: line.moms_rate ?? '',
      }
      const boxes: [string, string][] = [
        ['ingredient', item.ingredientText],
        ['text', item.text],
        ['packs', item.packs],
        ['size', item.size],
        ['unit', item.unit],
        ['total', item.total],
        ['momsRate', item.momsRate],
      ]
      for (const [field, value] of boxes) if (value !== '') marks.push(`i:${key}:${field}`)
      if (line.warnings.length > 0) notes[key] = line.warnings
      items.push(item)
      return
    }
    const kind: OtherKind = (OTHER_KINDS as readonly string[]).includes(line.kind)
      ? (line.kind as OtherKind)
      : 'other'
    const target = line.attaches_to_line ? keyOfLine.get(line.attaches_to_line) : undefined
    const other: OtherValues = {
      ...emptyOther(key),
      kind,
      text: line.text,
      total: line.line_total ?? '',
      attachesTo: target === undefined ? '' : String(target),
      suggested:
        line.kind_source === 'memory' || line.kind_source === 'words' ? line.kind_source : '',
    }
    marks.push(`o:${key}:kind`)
    if (other.text !== '') marks.push(`o:${key}:text`)
    if (other.total !== '') marks.push(`o:${key}:total`)
    if (other.attachesTo !== '') marks.push(`o:${key}:attachesTo`)
    others.push(other)
  })

  return { header, items, others, marks, notes }
}
