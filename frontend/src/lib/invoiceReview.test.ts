import { describe, expect, it } from 'vitest'
import type { Ingredient } from '../api/ingredients'
import {
  activeItems,
  blockers,
  domId,
  emptyHeader,
  emptyItem,
  emptyOther,
  archivedNamed,
  ingredientNamed,
  nameKey,
  isCheckable,
  locate,
  markId,
  toDraft,
  withoutItem,
  type ItemValues,
  type OtherValues,
} from './invoiceReview'

const COLA = { id: 'cola', name: 'Läsk', unit_family: 'volume', archived: false } as Ingredient
const OLD = { id: 'old', name: 'Gammal', unit_family: 'volume', archived: true } as Ingredient
const INGREDIENTS = [COLA, OLD]

const header = { ...emptyHeader('2026-12-09'), supplier: 'Grossisten' }

function item(key: number, extra: Partial<ItemValues> = {}): ItemValues {
  return {
    ...emptyItem(key),
    ingredientText: 'Läsk',
    packs: '96',
    size: '33',
    total: '1056',
    ...extra,
  }
}
function other(key: number, extra: Partial<OtherValues> = {}): OtherValues {
  return { ...emptyOther(key), kind: 'freight', text: 'Frakt', total: '150', ...extra }
}

describe('matching a typed ingredient name', () => {
  it('ignores case and spaces, and never matches an archived or unknown ingredient', () => {
    expect(ingredientNamed(' LÄSK ', INGREDIENTS)).toBe(COLA)
    expect(ingredientNamed('Gammal', INGREDIENTS)).toBeUndefined()
    expect(ingredientNamed('Läs', INGREDIENTS)).toBeUndefined()
    expect(ingredientNamed('', INGREDIENTS)).toBeUndefined()
  })
})

describe('the same name as the API means it', () => {
  it('ignores case, extra spaces and the way å/ä/ö are written', () => {
    expect(nameKey('  LJUS   Lager ')).toBe('ljus lager')
    expect(nameKey('MJÖL')).toBe(nameKey('mjöl'))
    expect(nameKey('Mjöl')).toBe(nameKey('Mjöl')) // o + combining dots = ö
    expect(nameKey('Läsk')).not.toBe(nameKey('Lä sk'))
  })
  it('finds an archived ingredient separately from an active one', () => {
    expect(archivedNamed('gammal', INGREDIENTS)).toBe(OLD)
    expect(archivedNamed('Läsk', INGREDIENTS)).toBeUndefined()
  })
})

describe('what is sent', () => {
  it('sends items first, then other lines, then the pant typed on an item', () => {
    const draft = toDraft(
      header,
      {
        items: [item(1, { pant: '96' }), item(2, { ingredientText: 'läsk', total: '500' })],
        others: [
          other(7),
          other(8, { kind: 'pant', text: 'Pant 24x33cl', total: '96', attachesTo: '2' }),
        ],
      },
      INGREDIENTS,
      'Pant',
    )
    expect(draft.lines.map((l) => [l.kind, l.line_total, l.attaches_to_line ?? null])).toEqual([
      ['ingredient', '1056', null],
      ['ingredient', '500', null],
      ['freight', '150', null],
      ['pant', '96', 2], // attached to item number 2 (found by key, sent as a line number)
      ['pant', '96', 1], // the pant box of item 1, after everything else
    ])
  })

  it('defaults the text to the ingredient name, but keeps a typed text', () => {
    const lines = toDraft(
      header,
      { items: [item(1), item(2, { text: '  Läsk 24x33cl  ' })], others: [] },
      INGREDIENTS,
      'Pant',
    ).lines
    expect(lines.map((l) => l.text)).toEqual(['Läsk', 'Läsk 24x33cl'])
    expect(lines[0].ingredient_id).toBe('cola')
  })

  it('leaves the total out when it is blank and sends it when typed', () => {
    const rows = { items: [item(1)], others: [] }
    expect('total_ex_moms' in toDraft(header, rows, INGREDIENTS, 'Pant')).toBe(false)
    const typed = toDraft({ ...header, totalExMoms: '1 056,00 ' }, rows, INGREDIENTS, 'Pant')
    expect(typed.total_ex_moms).toBe('1 056,00') // only trimmed: the API judges it
  })

  it('ignores an empty row and sends an unknown ingredient as no ingredient', () => {
    const rows = {
      items: [item(1, { ingredientText: 'Okänd' }), emptyItem(2)],
      others: [emptyOther(3)],
    }
    const draft = toDraft(header, rows, INGREDIENTS, 'Pant')
    expect(draft.lines).toHaveLength(1)
    expect(draft.lines[0]).toMatchObject({ ingredient_id: null, text: 'Okänd' })
  })

  it('only a pant or discount carries an attachment; a pointing at a removed item is dropped', () => {
    const rows = { items: [item(1)], others: [other(5, { attachesTo: '1' })] }
    expect(toDraft(header, rows, INGREDIENTS, 'Pant').lines[1].attaches_to_line).toBeUndefined()
    const gone = withoutItem(
      { items: [item(1), item(2)], others: [other(5, { kind: 'pant', attachesTo: '1' })] },
      1,
    )
    expect(gone.items.map((i) => i.key)).toEqual([2])
    expect(gone.others[0].attachesTo).toBe('')
  })
})

describe('putting an API problem on the right box', () => {
  const rows = {
    items: [item(1), emptyItem(9), item(2, { pant: '96' }), item(3, { pant: '50' })],
    others: [other(7), other(8, { kind: 'pant' })],
  }
  // sent as: items 1..3 (the empty row is skipped), others 4..5, pant boxes 6 (item 2), 7 (item 3)
  const at = (line: number | null, field: string) => locate({ line, field, code: 'x' }, rows)

  it('finds header, item, other and pant-box problems', () => {
    expect(at(null, 'supplier_name')).toEqual({ group: 'header', key: 0, field: 'supplier' })
    expect(at(2, 'packs')).toEqual({ group: 'item', key: 2, field: 'packs' })
    expect(at(1, 'ingredient_id')).toEqual({ group: 'item', key: 1, field: 'ingredient' })
    expect(at(5, 'attaches_to_line')).toEqual({ group: 'other', key: 8, field: 'attachesTo' })
    expect(at(4, 'line_total')).toEqual({ group: 'other', key: 7, field: 'total' })
    expect(at(6, 'line_total')).toEqual({ group: 'item', key: 2, field: 'pant' })
    expect(at(7, 'line_total')).toEqual({ group: 'item', key: 3, field: 'pant' })
  })

  it('gives nothing for a line that does not exist', () => {
    expect(at(99, 'line_total')).toBeNull()
  })

  it('names the box in the page and its AI mark', () => {
    const ref = { group: 'item' as const, key: 2, field: 'packs' }
    expect(domId(ref)).toBe('item-2-packs')
    expect(markId(ref)).toBe('i:2:packs')
    expect(domId({ group: 'header', key: 0, field: 'supplier' })).toBe('invoice-supplier')
  })
})

describe('what stops Save', () => {
  const rows = (items: ItemValues[], others: OtherValues[] = []) => ({ items, others })
  const codes = (r: ReturnType<typeof rows>, h = header) =>
    blockers(h, r, INGREDIENTS).map((b) => [b.code, b.n])

  it('a complete draft has no blocker', () => {
    expect(codes(rows([item(1)], [other(2)]))).toEqual([])
  })

  it('names the first thing missing, with its row number', () => {
    expect(codes(rows([item(1), item(2, { packs: '', total: '' })]))).toEqual([
      ['packs', 2],
      ['total', 2],
    ])
    expect(codes(rows([item(1, { ingredientText: '' })]))).toEqual([['ingredient', 1]])
    expect(codes(rows([item(1, { ingredientText: 'Läsks' })]))).toEqual([['ingredient', 1]])
    expect(codes(rows([item(1, { size: '' })]))).toEqual([['size', 1]])
    expect(codes(rows([item(1, { unit: '' })]))).toEqual([['unit', 1]]) // an upload may leave it
    expect(codes(rows([], [other(1, { text: '' })]))).toEqual([['otherText', 1]])
    expect(codes(rows([], [other(1, { total: '' })]))).toEqual([['otherTotal', 1]])
  })

  it('a blank supplier or no lines at all blocks too', () => {
    expect(codes(rows([item(1)]), { ...header, supplier: ' ' })).toEqual([['supplier', 0]])
    expect(codes(rows([emptyItem(1)]))).toEqual([['noLines', 0]])
  })

  it('only a complete draft is worth an automatic check', () => {
    expect(isCheckable(header, rows([item(1)]), INGREDIENTS)).toBe(true)
    expect(isCheckable(header, rows([item(1), item(2, { packs: '' })]), INGREDIENTS)).toBe(false)
    expect(isCheckable(header, rows([emptyItem(1)]), INGREDIENTS)).toBe(false)
  })

  it('an empty row is not a row', () => {
    expect(activeItems([emptyItem(1), item(2)])).toHaveLength(1)
  })
})
