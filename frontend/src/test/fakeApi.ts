import { vi } from 'vitest'

// A pretend API for tests. Give it an answer per "METHOD /path"; it records every request so
// tests can check what was sent (for example the CSRF header).
type Answer = (request: Request) => Response | Promise<Response>

export function fakeApi(answers: Record<string, Answer>) {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      requests.push(request)
      const key = `${request.method} ${new URL(request.url).pathname}`
      const answer = answers[key]
      if (!answer) throw new Error(`No fake answer for ${key}`)
      return answer(request)
    }),
  )
  return requests
}

export function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export function apiError(status: number, code: string) {
  return json({ detail: { code } }, status)
}

export const ME = {
  user: { id: 'u1', email: 'anna@example.com', name: null },
  venues: [],
  csrf_token: 'csrf-123',
}

export const ME_WITH_VENUE = {
  ...ME,
  venues: [{ id: 'v1', name: 'Baren', role: 'owner' }],
}

// An ingredient as the API sends it, for tests. Override what a test cares about.
export function ingredient(name: string, extra: Record<string, unknown> = {}) {
  return {
    id: `id-${name}`,
    name,
    unit_family: 'volume',
    archived: false,
    current_price: null,
    ...extra,
  }
}

export function currentPrice(rounded: string, exact = rounded, unit = 'l') {
  return {
    id: 'p1',
    price: '312',
    packs: '1',
    pack_size: '70',
    pack_unit: 'cl',
    cost_per_base_unit: '0.4457142857',
    shown: { unit, exact, rounded },
    effective_on: '2026-12-01',
    source: 'manual',
    created_at: '2026-12-01T10:00:00Z',
  }
}

export const UNITS = {
  families: [
    { family: 'volume', base_unit: 'ml', display_unit: 'l' },
    { family: 'weight', base_unit: 'g', display_unit: 'kg' },
    { family: 'count', base_unit: 'piece', display_unit: 'piece' },
  ],
  units: [
    { unit: 'ml', family: 'volume', to_base: '1' },
    { unit: 'cl', family: 'volume', to_base: '10' },
    { unit: 'dl', family: 'volume', to_base: '100' },
    { unit: 'l', family: 'volume', to_base: '1000' },
    { unit: 'g', family: 'weight', to_base: '1' },
    { unit: 'kg', family: 'weight', to_base: '1000' },
    { unit: 'piece', family: 'count', to_base: '1' },
  ],
}

// One row of the price history, as the API sends it.
export function priceRow(
  id: string,
  date: string,
  extra: Partial<{
    price: string
    packs: string
    pack_size: string
    pack_unit: string
    rounded: string
    exact: string
  }> = {},
) {
  const { rounded = '39.39', exact = '39.3939394', ...typed } = extra
  return {
    id,
    price: '312',
    packs: '24',
    pack_size: '33',
    pack_unit: 'cl',
    cost_per_base_unit: '0.0393939394',
    shown: { unit: 'l', exact, rounded },
    effective_on: date,
    source: 'manual',
    created_at: `${date}T10:00:00Z`,
    ...typed,
  }
}

// An ingredient with its history, as GET /ingredients/{id} sends it.
export function detail(
  name: string,
  prices: ReturnType<typeof priceRow>[],
  extra: Record<string, unknown> = {},
) {
  return {
    id: `id-${name}`,
    name,
    unit_family: 'volume',
    archived: false,
    current_price: prices[0] ?? null,
    prices,
    ...extra,
  }
}
