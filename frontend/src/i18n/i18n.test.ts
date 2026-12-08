import { describe, expect, it } from 'vitest'
import en from './en.json'
import sv from './sv.json'

// Every text must exist in both languages, so nobody ever sees a missing sentence.
function keys(object: Record<string, unknown>, prefix = ''): string[] {
  return Object.entries(object).flatMap(([key, value]) =>
    typeof value === 'object' && value !== null
      ? keys(value as Record<string, unknown>, `${prefix}${key}.`)
      : [`${prefix}${key}`],
  )
}

describe('translations', () => {
  it('has the same keys in Swedish and English', () => {
    expect(keys(en).sort()).toEqual(keys(sv).sort())
  })
})

// Every error code the ingredient routes can answer has a sentence in both languages.
const INGREDIENT_ERROR_CODES = [
  'invalid_ingredient_name',
  'invalid_price',
  'invalid_packs',
  'invalid_pack_size',
  'invalid_amount',
  'unit_not_in_family',
  'invalid_date',
  'date_in_future',
  'duplicate_ingredient_name',
  'ingredient_archived',
  'not_found',
  'invalid_request',
]

// The codes the invoice routes answer (also what "problems" in a refused draft can hold).
// Hand-written, like the list above: a new API code needs a sentence AND a line here.
const INVOICE_ERROR_CODES = [
  'invalid_invoice',
  'invalid_supplier',
  'invalid_invoice_number',
  'invalid_total',
  'invalid_rounding',
  'invoice_has_no_lines',
  'too_many_lines',
  'invalid_kind',
  'invalid_line_text',
  'invalid_moms_rate',
  'ingredient_required',
  'ingredient_not_found',
  'ingredient_not_allowed',
  'attach_target_invalid',
  'price_not_positive',
  'duplicate_invoice',
  'total_mismatch_not_acknowledged',
  'auto_add_off',
  'too_many_new_ingredients',
  'not_allowed',
  'file_too_big', // M3.5: the upload
  'unsupported_file',
  'daily_limit',
  'extractor_failed',
  'batch_used',
  'pick_ingredient', // not from the API: said by the review screen itself
  'fill_in',
]

describe('error sentences', () => {
  it.each([...INGREDIENT_ERROR_CODES, ...INVOICE_ERROR_CODES])(
    'has a sentence for %s in both languages',
    (code) => {
      const sentences = [sv, en].map(
        (language) => (language.errors as Record<string, string>)[code],
      )
      for (const sentence of sentences) expect(sentence?.length).toBeGreaterThan(5)
    },
  )

  it('has a unit label in both languages for every unit the API knows', () => {
    for (const unit of ['ml', 'cl', 'dl', 'l', 'g', 'kg', 'piece']) {
      expect((sv.units as Record<string, string>)[unit]).toBeTruthy()
      expect((en.units as Record<string, string>)[unit]).toBeTruthy()
    }
  })
})
