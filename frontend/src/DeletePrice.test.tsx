import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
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
const NEW = priceRow('p2', '2026-12-01', { price: '400', packs: '1', pack_size: '70' })
const OLD = priceRow('p1', '2026-06-01')

// The ingredient page. Deleting removes the row from what the page lists next, like the real API
// (unless `fail` answers with an error instead).
function serve(fail?: () => Response) {
  let rows = [NEW, OLD]
  const remove = (id: string) => () => {
    if (fail) return fail()
    rows = rows.filter((row) => row.id !== id)
    return new Response(null, { status: 204 })
  }
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json(UNITS),
    [`GET ${PATH}`]: () => json(detail('Vodka', rows)),
    'GET /api/venues/v1/ingredients': () => json([ingredient('Vodka')]),
    [`DELETE ${PATH}/prices/p2`]: remove('p2'),
    [`DELETE ${PATH}/prices/p1`]: remove('p1'),
  })
}

const deletes = (requests: Request[]) => requests.filter((r) => r.method === 'DELETE')
const gets = (requests: Request[]) =>
  requests.filter((r) => r.method === 'GET' && new URL(r.url).pathname === PATH)

async function open(heading = 'Prishistorik (utan moms)') {
  renderApp('/v/v1/ingredients/id-Vodka')
  await screen.findByRole('heading', { name: heading })
}

const deleteButton = (date: string, typed: string) =>
  screen.getByRole('button', { name: `Ta bort priset från ${date} (${typed})` })

describe('deleting a price', () => {
  it('has a button per row that says which price it is about', async () => {
    serve()
    await open()
    expect(deleteButton('2026-12-01', '1 × 70 cl för 400 kr')).toHaveTextContent('Ta bort')
    expect(deleteButton('2026-06-01', '24 × 33 cl för 312 kr')).toHaveTextContent('Ta bort')
  })

  it('first asks, naming the price, and sends nothing yet; the cursor lands on Avbryt', async () => {
    const requests = serve()
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    expect(
      screen.getByText('Ta bort priset från 2026-12-01 (1 × 70 cl för 400 kr)?'),
    ).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Avbryt' })).toHaveFocus())
    expect(deletes(requests)).toHaveLength(0)
  })

  it('goes back to the button on Avbryt, with the cursor on it', async () => {
    const requests = serve()
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    fireEvent.click(screen.getByRole('button', { name: 'Avbryt' }))
    expect(screen.queryByRole('button', { name: 'Ja, ta bort' })).toBeNull()
    await waitFor(() => expect(deleteButton('2026-12-01', '1 × 70 cl för 400 kr')).toHaveFocus())
    expect(deletes(requests)).toHaveLength(0)
  })

  it('goes back on Esc too', async () => {
    serve()
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    fireEvent.keyDown(screen.getByRole('button', { name: 'Avbryt' }), { key: 'Escape' })
    expect(screen.queryByRole('button', { name: 'Ja, ta bort' })).toBeNull()
  })

  it('asks about one row at a time', async () => {
    serve()
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    fireEvent.click(deleteButton('2026-06-01', '24 × 33 cl för 312 kr'))
    expect(screen.getAllByRole('button', { name: 'Ja, ta bort' })).toHaveLength(1)
    expect(screen.getByText(/Ta bort priset från 2026-06-01 .*\?/)).toBeInTheDocument()
  })

  it('deletes after "Ja", once, then shows the fresh history and puts the cursor on its heading', async () => {
    const requests = serve()
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    const yes = screen.getByRole('button', { name: 'Ja, ta bort' })
    fireEvent.click(yes)
    fireEvent.click(yes)
    expect(await screen.findByText('Priset är borttaget.')).toBeInTheDocument()
    expect(deletes(requests)).toHaveLength(1)
    expect(deletes(requests)[0].headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByRole('heading', { name: 'Prishistorik (utan moms)' })).toHaveFocus()
    expect(gets(requests).length).toBeGreaterThanOrEqual(2)
  })

  it('lets the older price take over when the current one is deleted', async () => {
    serve()
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    fireEvent.click(screen.getByRole('button', { name: 'Ja, ta bort' }))
    await screen.findByText('Priset är borttaget.')
    const row = screen.getByRole('listitem')
    expect(within(row).getByText('2026-06-01')).toBeInTheDocument()
    expect(within(row).getByText('Gäller nu')).toBeInTheDocument()
  })

  it('shows "no price yet" after the last price is deleted, and keeps the ingredient', async () => {
    serve()
    await open()
    for (const [date, typed] of [
      ['2026-12-01', '1 × 70 cl för 400 kr'],
      ['2026-06-01', '24 × 33 cl för 312 kr'],
    ]) {
      fireEvent.click(deleteButton(date, typed))
      fireEvent.click(screen.getByRole('button', { name: 'Ja, ta bort' }))
      await screen.findByText('Priset är borttaget.')
    }
    expect(screen.queryAllByRole('listitem')).toHaveLength(0)
    expect(screen.getByText(/Inga priser än/)).toBeInTheDocument()
    expect(screen.getByText(/Pris just nu/).parentElement).toHaveTextContent('Inget pris än')
    expect(screen.getByRole('heading', { name: 'Vodka' })).toBeInTheDocument()
  })

  it('refreshes and says so when the price is already gone', async () => {
    const requests = serve(() => apiError(404, 'not_found'))
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    fireEvent.click(screen.getByRole('button', { name: 'Ja, ta bort' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi hittar inte det du letar efter')
    await waitFor(() => expect(gets(requests).length).toBeGreaterThanOrEqual(2))
  })

  it('shows any other error and lets the person try again', async () => {
    serve(() => apiError(500, 'unknown'))
    await open()
    fireEvent.click(deleteButton('2026-12-01', '1 × 70 cl för 400 kr'))
    fireEvent.click(screen.getByRole('button', { name: 'Ja, ta bort' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Något gick fel')
    expect(screen.getByRole('button', { name: 'Ja, ta bort' })).toBeEnabled()
  })

  it('speaks English in English', async () => {
    await act(() => i18n.changeLanguage('en'))
    serve()
    await open('Price history (excl. VAT)')
    expect(
      screen.getByRole('button', {
        name: 'Delete the price from 2026-12-01 (1 × 70 cl for 400 kr)',
      }),
    ).toHaveTextContent('Delete')
  })
})
