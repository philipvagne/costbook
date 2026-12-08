import { act, cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import {
  apiError,
  currentPrice,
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

function serve(answer: () => Response) {
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json(UNITS),
    [`GET ${PATH}`]: answer,
    'GET /api/venues/v1/ingredients': () =>
      json([ingredient('Vodka', { current_price: currentPrice('445.71') })]),
  })
}

describe('ingredient page', () => {
  it('shows a loading message while the ingredient is on its way', async () => {
    serve(() => new Promise<Response>(() => {}) as unknown as Response)
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByText('Hämtar ingredienser …')).toBeInTheDocument()
  })

  it('shows a friendly error with a retry button, and retry works', async () => {
    let fail = true
    serve(() => (fail ? apiError(500, 'unknown') : json(detail('Vodka', []))))
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByRole('alert')).toHaveTextContent('Något gick fel')
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Försök igen' }))
    expect(await screen.findByRole('heading', { name: 'Vodka' })).toBeInTheDocument()
  })

  it.each([
    ['an ingredient that is not yours', 404, 'not_found'],
    ['a broken address', 422, 'invalid_request'],
  ])('shows the not-found page for %s', async (_name, status, code) => {
    serve(() => apiError(status, code))
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi hittar inte')
  })

  it('shows the history as the API sent it, with the current price marked by its id', async () => {
    // The "current" one is NOT the first row here: the mark must follow the id, not the position.
    const rows = [
      priceRow('p3', '2026-12-01', { price: '400', pack_size: '70', packs: '1', rounded: '57.14' }),
      priceRow('p2', '2026-06-01'),
      priceRow('p1', '2026-01-01', { price: '300' }),
    ]
    serve(() => json(detail('Vodka', rows, { current_price: rows[1] })))
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByRole('heading', { name: 'Prishistorik (utan moms)' })).toBeVisible()
    const items = screen.getAllByRole('listitem')
    expect(items.map((li) => li.textContent?.slice(0, 10))).toEqual([
      '2026-12-01',
      '2026-06-01',
      '2026-01-01',
    ])
    expect(within(items[0]).getByText('1 × 70 cl för 400 kr')).toBeInTheDocument()
    expect(within(items[0]).queryByText('Gäller nu')).toBeNull()
    expect(within(items[1]).getByText('24 × 33 cl för 312 kr')).toBeInTheDocument()
    expect(within(items[1]).getByText('39,39 kr per l')).toBeInTheDocument()
    expect(within(items[1]).getByText('Gäller nu')).toBeInTheDocument()
    expect(within(items[2]).queryByText('Gäller nu')).toBeNull()
    expect(screen.getByText(/Pris just nu/).parentElement).toHaveTextContent('39,39 kr per l')
  })

  it('shows decimals with a comma in Swedish and a dot in English', async () => {
    serve(() =>
      json(detail('Vodka', [priceRow('p1', '2026-06-01', { price: '312.5', pack_size: '0.5' })])),
    )
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByText('24 × 0,5 cl för 312,5 kr')).toBeInTheDocument()
    await act(() => i18n.changeLanguage('en'))
    expect(screen.getByText('24 × 0.5 cl for 312.5 kr')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Price history (excl. VAT)' })).toBeVisible()
  })

  it('says so when there is no price yet', async () => {
    serve(() => json(detail('Vodka', [])))
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByText(/Inga priser än/)).toBeInTheDocument()
    expect(screen.getByText(/Pris just nu/).parentElement).toHaveTextContent('Inget pris än')
  })

  it('goes back to the list, and keeps "show archived" on for an archived ingredient', async () => {
    serve(() => json(detail('Vodka', [], { archived: true })))
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByText('(Arkiverad)')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Tillbaka till ingredienser' })).toHaveAttribute(
      'href',
      '/v/v1/ingredients?archived=1',
    )
  })

  it('has a plain back link for a live ingredient', async () => {
    serve(() => json(detail('Vodka', [])))
    renderApp('/v/v1/ingredients/id-Vodka')
    expect(await screen.findByRole('link', { name: 'Tillbaka till ingredienser' })).toHaveAttribute(
      'href',
      '/v/v1/ingredients',
    )
  })

  it('is reached by clicking the name in the list', async () => {
    serve(() => json(detail('Vodka', [priceRow('p1', '2026-06-01')])))
    renderApp('/v/v1/ingredients')
    fireEvent.click(await screen.findByRole('link', { name: 'Vodka' }))
    expect(await screen.findByRole('heading', { name: 'Prishistorik (utan moms)' })).toBeVisible()
  })
})
