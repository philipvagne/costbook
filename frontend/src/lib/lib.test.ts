import { describe, expect, it } from 'vitest'
import { hasSpaceInside, tidyAmount } from './amounts'
import { isCheaperThanOneOre, sortByName, stockholmToday, withDecimalSeparator } from './format'
import { DEFAULT_UNIT, unitAfterKindChange, unitsOfFamily, type UnitsInfo } from './units'

describe('typed amounts', () => {
  it('does not mind a separator at the end while typing, and drops it when sending', () => {
    expect(tidyAmount('5,')).toBe('5')
    expect(tidyAmount('5.')).toBe('5')
    expect(tidyAmount(' 312,50 ')).toBe('312,50')
    expect(tidyAmount('5,5')).toBe('5,5') // untouched: the API judges the rest
    expect(tidyAmount('1e5')).toBe('1e5')
  })

  it('notices a space inside a number, but not around it', () => {
    expect(hasSpaceInside('1 250')).toBe(true)
    expect(hasSpaceInside(' 1250 ')).toBe(false)
    expect(hasSpaceInside('')).toBe(false)
  })
})

describe('showing prices', () => {
  it('uses a comma in Swedish and a dot in English', () => {
    expect(withDecimalSeparator('445.71', 'sv')).toBe('445,71')
    expect(withDecimalSeparator('445.71', 'en')).toBe('445.71')
  })

  it('recognises a price that would show as 0.00', () => {
    expect(isCheaperThanOneOre({ unit: 'l', exact: '0.001', rounded: '0.00' })).toBe(true)
    expect(isCheaperThanOneOre({ unit: 'l', exact: '0.01', rounded: '0.01' })).toBe(false)
    expect(isCheaperThanOneOre({ unit: 'l', exact: '10.001', rounded: '10.00' })).toBe(false)
  })
})

describe('the day in Stockholm', () => {
  it.each([
    ['2026-01-15T22:59:59Z', '2026-01-15'], // winter: Stockholm midnight is 23:00 UTC
    ['2026-01-15T23:00:00Z', '2026-01-16'],
    ['2026-07-15T21:59:59Z', '2026-07-15'], // summer: Stockholm midnight is 22:00 UTC
    ['2026-07-15T22:00:00Z', '2026-07-16'],
  ])('%s is %s in Stockholm', (utc, day) => {
    expect(stockholmToday(new Date(utc))).toBe(day)
  })
})

describe('sorting', () => {
  it('sorts in Swedish order: å, ä, ö after z, and keeps equal names in the given order', () => {
    const names = ['Öl', 'zebra', 'Ärta', 'apa', 'Åsa', 'Zeta']
    expect(sortByName(names.map((name) => ({ name }))).map((i) => i.name)).toEqual([
      'apa',
      'zebra',
      'Zeta',
      'Åsa',
      'Ärta',
      'Öl',
    ])
    const same = [
      { name: 'Vodka', id: 1 },
      { name: 'Vodka', id: 2 },
    ]
    expect(sortByName(same).map((i) => i.id)).toEqual([1, 2])
  })

  it('does not change the list it was given', () => {
    const list = [{ name: 'b' }, { name: 'a' }]
    sortByName(list)
    expect(list.map((i) => i.name)).toEqual(['b', 'a'])
  })
})

describe('units', () => {
  const info: UnitsInfo = {
    families: [],
    units: [
      { unit: 'cl', family: 'volume', to_base: '10' },
      { unit: 'l', family: 'volume', to_base: '1000' },
      { unit: 'kg', family: 'weight', to_base: '1000' },
      { unit: 'g', family: 'weight', to_base: '1' },
      { unit: 'piece', family: 'count', to_base: '1' },
    ],
  }

  it('lists the units of one kind', () => {
    expect(unitsOfFamily(info, 'weight')).toEqual(['kg', 'g'])
    expect(unitsOfFamily(undefined, 'weight')).toEqual([])
  })

  it('keeps the unit when the kind changes and it still fits, else uses the default', () => {
    expect(unitAfterKindChange('l', 'volume', info)).toBe('l')
    expect(unitAfterKindChange('l', 'weight', info)).toBe(DEFAULT_UNIT.weight)
    expect(unitAfterKindChange('cl', 'count', info)).toBe('piece')
  })
})
