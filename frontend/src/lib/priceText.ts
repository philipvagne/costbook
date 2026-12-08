import type { TFunction } from 'i18next'
import type { PriceRow } from '../api/ingredients'
import { isCheaperThanOneOre, withDecimalSeparator, type Shown } from './format'

// A price as one sentence: "445,71 kr per l", or "under 0,01 kr per l" for a price too small to
// show in öre (never "0,00 kr"). The API worked the number out; this only chooses the words.
export function priceSentence(shown: Shown, t: TFunction, language: string): string {
  const unit = t(`units.${shown.unit}`)
  if (isCheaperThanOneOre(shown)) {
    return t('ingredients.priceCheap', { limit: withDecimalSeparator('0.01', language), unit })
  }
  return t('ingredients.price', { price: withDecimalSeparator(shown.rounded, language), unit })
}

// What was typed for one price, as a sentence: "24 × 33 cl för 312 kr". The numbers are the
// API's own text, only with a decimal comma in Swedish.
export function typedSentence(row: PriceRow, t: TFunction, language: string): string {
  return t('ingredients.typed', {
    packs: row.packs,
    size: withDecimalSeparator(row.pack_size, language),
    unit: t(`units.${row.pack_unit}`),
    price: withDecimalSeparator(row.price, language),
  })
}
