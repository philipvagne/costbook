import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import sv from './i18n/sv.json'
import { stockholmToday } from './lib/format'
import {
  apiError,
  detail,
  fakeApi,
  ingredient,
  json,
  ME_WITH_VENUE,
  priceRow,
  UNITS,
} from './test/fakeApi'
import { renderApp } from './test/renderApp'

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const PATH = '/api/venues/v1/ingredients/id-Vodka'
const PRICE = 'Vad kostade det? (kr, utan moms)'

// Serves the ingredient page. `after` is what the page shows once something was saved.
function serve(
  post: () => Response,
  state = () => detail('Vodka', [priceRow('p1', '2026-06-01')]),
) {
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json(UNITS),
    [`GET ${PATH}`]: () => json(state()),
    [`POST ${PATH}/prices`]: post,
    'GET /api/venues/v1/ingredients': () => json([ingredient('Vodka')]),
  })
}

const posts = (requests: Request[]) => requests.filter((r) => r.method === 'POST')
const gets = (requests: Request[]) =>
  requests.filter((r) => r.method === 'GET' && new URL(r.url).pathname === PATH)

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}
const save = () => fireEvent.click(screen.getByRole('button', { name: 'Spara' }))

async function open() {
  renderApp('/v/v1/ingredients/id-Vodka')
  await screen.findByLabelText(PRICE)
}

function fill() {
  type(PRICE, '312,50')
  type('Antal förpackningar', '1')
  type('Storlek på en förpackning', '70')
}

const added = (id: string, date: string) => ({
  price: priceRow(id, date, { rounded: '445.71' }),
  current_price: priceRow(id, date, { rounded: '445.71' }),
})

describe('adding a price to an ingredient', () => {
  it('sends the typed values as text, then refreshes the page and the list', async () => {
    let rows = [priceRow('p1', '2026-06-01')]
    const requests = serve(
      () => {
        rows = [priceRow('p2', stockholmToday()), ...rows]
        return json(added('p2', stockholmToday()), 201)
      },
      () => detail('Vodka', rows),
    )
    await open()
    fill()
    save()
    expect(await screen.findByText('Sparat: 445,71 kr per l')).toBeInTheDocument()
    const body = await posts(requests)[0].clone().json()
    expect(body).toEqual({
      price: '312,50',
      packs: '1',
      pack_size: '70',
      pack_unit: 'cl',
      effective_on: stockholmToday(),
    })
    expect(posts(requests)[0].headers.get('X-CSRF-Token')).toBe('csrf-123')
    // The history was fetched again and has the new row.
    await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(2))
    expect(gets(requests).length).toBeGreaterThanOrEqual(2)
    // Date kept, the rest cleared.
    expect(screen.getByLabelText('Datum')).toHaveValue(stockholmToday())
    expect(screen.getByLabelText(PRICE)).toHaveValue('')
  })

  it('says the current price is unchanged when an older date was added', async () => {
    serve(() =>
      json(
        {
          price: priceRow('p0', '2025-01-01'),
          current_price: priceRow('p1', '2026-06-01', { rounded: '39.39' }),
        },
        201,
      ),
    )
    await open()
    fill()
    save()
    expect(await screen.findByText(/fortfarande 39,39 kr per l/)).toBeInTheDocument()
  })

  it('follows the ingredient: a weight ingredient has weight units and no kind choice', async () => {
    serve(
      () => json(added('p2', '2026-06-02'), 201),
      () => detail('Vodka', [], { unit_family: 'weight' }),
    )
    await open()
    expect(
      within(screen.getByLabelText('Enhet'))
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['g', 'kg'])
    expect(screen.getByLabelText('Enhet')).toHaveValue('kg')
    expect(screen.queryByLabelText('Vätska')).toBeNull()
  })

  it('sends only once for a double press, and works again afterwards', async () => {
    const requests = serve(() => json(added('p2', '2026-06-02'), 201))
    await open()
    fill()
    const button = screen.getByRole('button', { name: 'Spara' })
    fireEvent.click(button)
    fireEvent.click(button)
    await screen.findByText(/Sparat: /)
    expect(posts(requests)).toHaveLength(1)
    fill()
    save()
    await waitFor(() => expect(posts(requests)).toHaveLength(2))
  })
})

const FIELD_ERRORS: [string, number, string][] = [
  ['invalid_price', 422, PRICE],
  ['invalid_amount', 422, PRICE],
  ['invalid_packs', 422, 'Antal förpackningar'],
  ['invalid_pack_size', 422, 'Storlek på en förpackning'],
  ['unit_not_in_family', 422, 'Enhet'],
  ['invalid_date', 422, 'Datum'],
  ['date_in_future', 422, 'Datum'],
]

describe('errors when adding a price', () => {
  it.each(FIELD_ERRORS)(
    '%s is shown at its field, which gets the cursor',
    async (code, status, label) => {
      serve(() => apiError(status, code))
      await open()
      fill()
      save()
      const message = await screen.findByRole('alert')
      expect(message).toHaveTextContent((sv.errors as Record<string, string>)[code])
      const field = screen.getByLabelText(label)
      expect(field).toHaveAttribute('aria-invalid', 'true')
      expect(field.getAttribute('aria-describedby')).toContain(message.id)
      await waitFor(() => expect(field).toHaveFocus())
    },
  )

  it.each([
    ['not_found', 404],
    ['invalid_request', 422],
  ])('%s is shown at the top of the form', async (code, status) => {
    serve(() => apiError(status, code))
    await open()
    fill()
    save()
    expect(await screen.findByRole('alert')).toHaveTextContent(
      (sv.errors as Record<string, string>)[code],
    )
    expect(document.querySelector('[aria-invalid]')).toBeNull()
  })

  it('shows "archived" and refreshes the page when it was archived in another tab', async () => {
    let archived = false
    const requests = serve(
      () => {
        archived = true // somebody archived it meanwhile
        return apiError(409, 'ingredient_archived')
      },
      () => detail('Vodka', [priceRow('p1', '2026-06-01')], { archived }),
    )
    await open()
    fill()
    save()
    expect(await screen.findByRole('alert')).toHaveTextContent(sv.errors.ingredient_archived)
    // The page asked again and now knows the ingredient is archived.
    expect(await screen.findByText('(Arkiverad)')).toBeInTheDocument()
    expect(gets(requests).length).toBeGreaterThanOrEqual(2)
    expect(screen.getByLabelText(PRICE)).toBeDisabled()
  })

  it('removes the "Sparat" line when the ingredient is archived on the same page', async () => {
    let archived = false
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/units': () => json(UNITS),
      [`GET ${PATH}`]: () => json(detail('Vodka', [priceRow('p1', '2026-06-01')], { archived })),
      [`POST ${PATH}/prices`]: () => json(added('p2', stockholmToday()), 201),
      [`PATCH ${PATH}`]: () => {
        archived = true
        return json(detail('Vodka', [priceRow('p1', '2026-06-01')], { archived }))
      },
      'GET /api/venues/v1/ingredients': () => json([ingredient('Vodka')]),
    })
    await open()
    fill()
    save()
    expect(await screen.findByText('Sparat: 445,71 kr per l')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Arkivera' }))
    expect(await screen.findByText('(Arkiverad)')).toBeInTheDocument()
    expect(screen.getByLabelText(PRICE)).toBeDisabled()
    expect(screen.queryByText('Sparat: 445,71 kr per l')).toBeNull()
  })
})
