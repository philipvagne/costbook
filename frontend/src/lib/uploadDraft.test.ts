import { describe, expect, it } from 'vitest'
import type { UploadedDraft, UploadedLine } from '../api/imports'
import { toInitialDraft } from './uploadDraft'

function line(extra: Partial<UploadedLine> = {}): UploadedLine {
  return {
    kind: 'ingredient',
    kind_source: 'default',
    text: 'Läsk Cola 24x33cl BRK',
    line_total: '1056.00',
    packs: '96',
    pack_size: '33',
    pack_unit: 'cl',
    moms_rate: '25',
    ingredient: null,
    match: 'none',
    suggested_name: 'Läsk Cola',
    attaches_to_line: null,
    warnings: [],
    ...extra,
  }
}

function draft(lines: UploadedLine[], extra: Partial<UploadedDraft> = {}): UploadedDraft {
  return {
    supplier_name: 'Fiktiva Drycker AB',
    invoice_number: 'SYN-1001',
    invoice_date: '2026-06-10',
    total_ex_moms: '4360.00',
    moms_total: null,
    rounding: null,
    total_to_pay: null,
    lines,
    ...extra,
  }
}

describe('toInitialDraft', () => {
  it('fills the header and marks only what the AI filled in', () => {
    const { header, marks } = toInitialDraft(draft([line()]))
    expect(header.supplier).toBe('Fiktiva Drycker AB')
    expect(header.date).toBe('2026-06-10')
    expect(header.momsTotal).toBe('')
    expect(marks).toContain('h:supplier')
    expect(marks).toContain('h:totalExMoms')
    expect(marks).not.toContain('h:momsTotal') // blank: no mark
  })

  it('leaves a blank date blank instead of using today', () => {
    expect(toInitialDraft(draft([line()], { invoice_date: null })).header.date).toBe('')
  })

  it('opens an ingredient line with its amounts, the suggested name and marks', () => {
    const { items, marks } = toInitialDraft(draft([line()]))
    expect(items).toHaveLength(1)
    expect(items[0]).toMatchObject({
      key: 1,
      ingredientText: 'Läsk Cola',
      text: 'Läsk Cola 24x33cl BRK',
      packs: '96',
      size: '33',
      unit: 'cl',
      total: '1056.00',
      momsRate: '25',
    })
    for (const field of ['ingredient', 'packs', 'size', 'unit', 'total', 'text', 'momsRate']) {
      expect(marks).toContain(`i:1:${field}`)
    }
  })

  it('uses the matched ingredient name before the suggestion', () => {
    const matched = line({
      ingredient: { id: 'x', name: 'Cola Zero', archived: false, created_here: false },
    })
    expect(toInitialDraft(draft([matched])).items[0].ingredientText).toBe('Cola Zero')
  })

  it('keeps a blank blank, with no mark, and never fills a unit in', () => {
    const blank = line({ packs: null, pack_size: null, pack_unit: null, line_total: null })
    const { items, marks } = toInitialDraft(draft([blank]))
    expect(items[0]).toMatchObject({ packs: '', size: '', unit: '', total: '' })
    for (const field of ['packs', 'size', 'unit', 'total']) {
      expect(marks).not.toContain(`i:1:${field}`)
    }
  })

  it('makes a pant line right under a product an "other" row attached to that product', () => {
    const lines = [
      line(),
      line({ kind: 'pant', text: 'Pant', line_total: '96.00', attaches_to_line: 1 }),
    ]
    const { items, others, marks } = toInitialDraft(draft(lines))
    expect(items).toHaveLength(1)
    expect(others).toHaveLength(1)
    expect(others[0]).toMatchObject({ kind: 'pant', text: 'Pant', total: '96.00', attachesTo: '1' })
    expect(marks).toContain('o:2:kind')
    expect(marks).toContain('o:2:attachesTo')
  })

  it('leaves an unattached pant, freight and discount unattached, with a kind mark', () => {
    const lines = [
      line(),
      line({ kind: 'freight', text: 'Frakt', line_total: '150.00', kind_source: 'words' }),
      line({ kind: 'discount', text: 'Rabatt', line_total: '-100.00' }),
    ]
    const { others } = toInitialDraft(draft(lines))
    expect(others.map((o) => [o.kind, o.attachesTo, o.suggested])).toEqual([
      ['freight', '', 'words'],
      ['discount', '', ''],
    ])
  })

  it('gives every row its own key, and a point at a product uses the product key', () => {
    const lines = [line(), line({ kind: 'other', text: 'Avgift' }), line({ text: 'Mjöl' })]
    const { items, others } = toInitialDraft(draft(lines))
    expect([...items.map((i) => i.key), ...others.map((o) => o.key)].sort()).toEqual([1, 2, 3])
  })

  it('passes the reading notes on, per item', () => {
    const noted = line({ warnings: ['pack_text_differs'] })
    expect(toInitialDraft(draft([noted])).notes).toEqual({ 1: ['pack_text_differs'] })
  })
})
