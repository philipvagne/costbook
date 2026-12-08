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

describe('error sentences', () => {
  it.each(INGREDIENT_ERROR_CODES)('has a sentence for %s in both languages', (code) => {
    const sentences = [sv, en].map((language) => (language.errors as Record<string, string>)[code])
    for (const sentence of sentences) expect(sentence?.length).toBeGreaterThan(5)
  })

  it('has a unit label in both languages for every unit the API knows', () => {
    for (const unit of ['ml', 'cl', 'dl', 'l', 'g', 'kg', 'piece']) {
      expect((sv.units as Record<string, string>)[unit]).toBeTruthy()
      expect((en.units as Record<string, string>)[unit]).toBeTruthy()
    }
  })
})
