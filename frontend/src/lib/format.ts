// Showing numbers and dates. No money maths in the browser: prices arrive from the API as text
// and are only re-dressed here (a decimal comma in Swedish).

export type Shown = { unit: string; exact: string; rounded: string }

// A price per litre that rounds to 0.00 would read "0,00 kr", which is wrong. The API's rounded
// text is compared as text (nothing is calculated) and such prices are shown as "under 0,01".
export function isCheaperThanOneOre(shown: Shown): boolean {
  return shown.rounded === '0.00'
}

export function withDecimalSeparator(text: string, language: string): string {
  return language === 'sv' ? text.replace('.', ',') : text
}

// Today's date in Stockholm as YYYY-MM-DD: the same day the API uses to refuse "future" prices.
// ("sv-SE" is only used because it writes dates in this order.)
export function stockholmToday(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Europe/Stockholm',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now)
}

// Swedish dictionary order (å, ä, ö after z). The API orders by plain byte order, which is the
// same everywhere but not what a Swede expects. Array.sort keeps equal names in the API's order.
const swedish = new Intl.Collator('sv')
export function sortByName<T extends { name: string }>(items: readonly T[]): T[] {
  return [...items].sort((a, b) => swedish.compare(a.name, b.name))
}
