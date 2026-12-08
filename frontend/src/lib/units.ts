import type { components } from '../api/schema'

export type UnitsInfo = components['schemas']['UnitsOut']
export type Family = 'volume' | 'weight' | 'count'

export const FAMILIES: readonly Family[] = ['volume', 'weight', 'count']

// What the unit box shows first for each kind: a bottle is usually in cl, flour in kg.
export const DEFAULT_UNIT: Record<Family, string> = { volume: 'cl', weight: 'kg', count: 'piece' }

export function unitsOfFamily(info: UnitsInfo | undefined, family: Family): string[] {
  return (info?.units ?? []).filter((u) => u.family === family).map((u) => u.unit)
}

// When the kind changes, keep the chosen unit if it still fits, otherwise use the new default.
export function unitAfterKindChange(current: string, family: Family, info: UnitsInfo | undefined) {
  return unitsOfFamily(info, family).includes(current) ? current : DEFAULT_UNIT[family]
}

// Which kind a unit belongs to (cl is volume, kg is weight, piece is count).
export function familyOfUnit(unit: string, info: UnitsInfo | undefined): Family | undefined {
  return info?.units.find((u) => u.unit === unit)?.family as Family | undefined
}
