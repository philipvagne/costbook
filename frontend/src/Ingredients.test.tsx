import { act, cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, currentPrice, fakeApi, ingredient, json, ME_WITH_VENUE } from './test/fakeApi'
import { renderApp } from './test/renderApp'

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function serve(ingredients: unknown[] | (() => Response)) {
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json({ families: [], units: [] }),
    'GET /api/venues/v1/ingredients': () =>
      typeof ingredients === 'function' ? ingredients() : json(ingredients),
  })
}

describe('ingredient list', () => {
  it('shows a loading message while the list is on its way', async () => {
    // An answer that never arrives keeps the page in its loading state.
    serve(() => new Promise<Response>(() => {}) as unknown as Response)
    renderApp('/v/v1/ingredients')
    expect(await screen.findByText('Hämtar ingredienser …')).toBeInTheDocument()
  })

  it('says what to do when there are no ingredients', async () => {
    serve([])
    renderApp('/v/v1/ingredients')
    expect(await screen.findByText(/Inga ingredienser än/)).toBeInTheDocument()
  })

  it('shows a friendly error with a retry button, and retry works', async () => {
    let fail = true
    serve(() => (fail ? apiError(500, 'unknown') : json([ingredient('Vodka')])))
    renderApp('/v/v1/ingredients')
    expect(await screen.findByRole('alert')).toHaveTextContent('Något gick fel')
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Försök igen' }))
    expect(await screen.findByText('Vodka')).toBeInTheDocument()
  })

  it('shows the not-found page for a venue that is not yours', async () => {
    serve(() => apiError(404, 'not_found'))
    renderApp('/v/v1/ingredients')
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi hittar inte')
  })

  it('lists ingredients in Swedish order, whatever order the API used', async () => {
    // The API's byte order puts Ö, Å, Ä in a different order than a Swede expects.
    serve(['Öl', 'zebra', 'Ärta', 'apa', 'Åsa'].map((name) => ingredient(name)))
    renderApp('/v/v1/ingredients')
    await screen.findByText('apa')
    const names = screen.getAllByRole('listitem').map((li) => li.firstChild?.textContent)
    expect(names).toEqual(['apa', 'zebra', 'Åsa', 'Ärta', 'Öl'])
  })

  it('shows the kind and the price with a decimal comma, or "no price yet"', async () => {
    serve([
      ingredient('Vodka', { current_price: currentPrice('445.71', '445.7142857') }),
      ingredient('Citron', { unit_family: 'count' }),
    ])
    renderApp('/v/v1/ingredients')
    const vodka = (await screen.findByText('Vodka')).closest('li')!
    expect(within(vodka).getByText('Vätska')).toBeInTheDocument()
    expect(within(vodka).getByText('445,71 kr per l')).toBeInTheDocument()
    expect(within(vodka).getByText('från 2026-12-01')).toBeInTheDocument()
    const lemon = screen.getByText('Citron').closest('li')!
    expect(within(lemon).getByText('Antal')).toBeInTheDocument()
    expect(within(lemon).getByText('Inget pris än')).toBeInTheDocument()
  })

  it('uses a dot, "piece" and English words in English', async () => {
    await act(() => i18n.changeLanguage('en'))
    serve([
      ingredient('Lime', {
        unit_family: 'count',
        current_price: currentPrice('2.50', '2.5', 'piece'),
      }),
    ])
    renderApp('/v/v1/ingredients')
    const lime = (await screen.findByText('Lime')).closest('li')!
    expect(within(lime).getByText('2.50 kr per piece')).toBeInTheDocument()
    expect(within(lime).getByText('Count')).toBeInTheDocument()
  })

  it('says "under 0,01" instead of "0,00 kr" for a very cheap price', async () => {
    serve([ingredient('Salt', { current_price: currentPrice('0.00', '0.0012', 'kg') })])
    renderApp('/v/v1/ingredients')
    const salt = (await screen.findByText('Salt')).closest('li')!
    expect(within(salt).getByText('under 0,01 kr per kg')).toBeInTheDocument()
    expect(salt).not.toHaveTextContent('0,00')
  })

  it('is reached from the venue page', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/v1': () => json({ id: 'v1', name: 'Baren', role: 'owner' }),
      'GET /api/units': () => json({ families: [], units: [] }),
      'GET /api/venues/v1/ingredients': () => json([]),
    })
    renderApp('/v/v1')
    fireEvent.click(await screen.findByRole('link', { name: 'Ingredienser' }))
    expect(await screen.findByText(/Inga ingredienser än/)).toBeInTheDocument()
  })
})
