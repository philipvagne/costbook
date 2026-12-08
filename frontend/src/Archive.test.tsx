import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import sv from './i18n/sv.json'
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

// The ingredient page. `state` is what the page shows next; a test changes it when the PATCH
// "happens", like the real API would.
function serve(
  state: { name: string; archived: boolean },
  patch: () => Response = () => json(ingredient(state.name)),
) {
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json(UNITS),
    [`GET ${PATH}`]: () =>
      json(detail(state.name, [priceRow('p1', '2026-06-01')], { id: 'id-Vodka', ...state })),
    'GET /api/venues/v1/ingredients': () => json([ingredient(state.name)]),
    [`PATCH ${PATH}`]: patch,
  })
}

const patches = (requests: Request[]) => requests.filter((r) => r.method === 'PATCH')
const bodyOf = (request: Request) => request.clone().json()
const detailGets = (requests: Request[]) =>
  requests.filter((r) => r.method === 'GET' && new URL(r.url).pathname === PATH)

async function open() {
  renderApp('/v/v1/ingredients/id-Vodka')
  await screen.findByRole('button', { name: 'Byt namn' })
}

describe('renaming', () => {
  it('opens a field with the name, and Avbryt closes it with the cursor back on "Byt namn"', async () => {
    serve({ name: 'Vodka', archived: false })
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Byt namn' }))
    expect(screen.getByLabelText('Namn')).toHaveValue('Vodka')
    fireEvent.click(screen.getByRole('button', { name: 'Avbryt' }))
    expect(screen.queryByLabelText('Namn')).toBeNull()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Byt namn' })).toHaveFocus())
  })

  it('saves the new name, refreshes page and list, and the cursor goes back to "Byt namn"', async () => {
    const state = { name: 'Vodka', archived: false }
    const requests = serve(state, () => {
      state.name = 'Smirnoff'
      return json(ingredient('Smirnoff'))
    })
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Byt namn' }))
    fireEvent.change(screen.getByLabelText('Namn'), { target: { value: '  Smirnoff ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Spara namn' }))
    expect(await screen.findByText('Namnet är sparat.')).toBeInTheDocument()
    expect(await bodyOf(patches(requests)[0])).toEqual({ name: 'Smirnoff' })
    expect(patches(requests)[0].headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(await screen.findByRole('heading', { name: 'Smirnoff' })).toBeInTheDocument()
    expect(detailGets(requests).length).toBeGreaterThanOrEqual(2)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Byt namn' })).toHaveFocus())
  })

  it.each([
    ['duplicate_ingredient_name', 409],
    ['invalid_ingredient_name', 422],
  ])('shows %s at the name field, which gets the cursor', async (code, status) => {
    serve({ name: 'Vodka', archived: false }, () => apiError(status, code))
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Byt namn' }))
    fireEvent.change(screen.getByLabelText('Namn'), { target: { value: 'Gin' } })
    fireEvent.click(screen.getByRole('button', { name: 'Spara namn' }))
    const message = await screen.findByRole('alert')
    expect(message).toHaveTextContent((sv.errors as Record<string, string>)[code])
    const field = screen.getByLabelText('Namn')
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(field.getAttribute('aria-describedby')).toBe(message.id)
    await waitFor(() => expect(field).toHaveFocus())
  })
})

describe('archiving and restoring', () => {
  it('archives without asking, then looks archived and takes no new prices', async () => {
    const state = { name: 'Vodka', archived: false }
    const requests = serve(state, () => {
      state.archived = true
      return json(ingredient('Vodka', { archived: true }))
    })
    await open()
    const button = screen.getByRole('button', { name: 'Arkivera' })
    fireEvent.click(button)
    fireEvent.click(button) // a double press sends once
    expect(await screen.findByText('Ingrediensen är arkiverad.')).toBeInTheDocument()
    expect(patches(requests)).toHaveLength(1)
    expect(await bodyOf(patches(requests)[0])).toEqual({ archived: true })
    expect(await screen.findByText('(Arkiverad)')).toBeInTheDocument()
    expect(screen.getByText(/Den här ingrediensen är arkiverad\./)).toBeInTheDocument()
    expect(screen.getByLabelText('Vad kostade det? (kr, utan moms)')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Återställ' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: 'Arkivera' })).toBeNull()
    // Still possible on an archived ingredient: rename, and delete a price.
    expect(screen.getByRole('button', { name: 'Byt namn' })).toBeEnabled()
    expect(screen.getByRole('button', { name: /^Ta bort priset/ })).toBeEnabled()
  })

  it('restores, and the page looks normal again', async () => {
    const state = { name: 'Vodka', archived: true }
    const requests = serve(state, () => {
      state.archived = false
      return json(ingredient('Vodka'))
    })
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Återställ' }))
    expect(await screen.findByText('Ingrediensen är återställd.')).toBeInTheDocument()
    expect(await bodyOf(patches(requests)[0])).toEqual({ archived: false })
    await waitFor(() => expect(screen.queryByText('(Arkiverad)')).toBeNull())
    expect(screen.getByLabelText('Vad kostade det? (kr, utan moms)')).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Arkivera' })).toBeInTheDocument()
  })

  it('opens the name field with the message when the name was taken meanwhile, and restores with a new name', async () => {
    const state = { name: 'Vodka', archived: true }
    let calls = 0
    const requests = serve(state, () => {
      calls += 1
      if (calls === 1) return apiError(409, 'duplicate_ingredient_name')
      state.archived = false
      state.name = 'Vodka (gammal)'
      return json(ingredient('Vodka (gammal)'))
    })
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Återställ' }))
    const message = await screen.findByRole('alert')
    expect(message).toHaveTextContent(sv.errors.duplicate_ingredient_name)
    const field = screen.getByLabelText('Namn')
    expect(field.getAttribute('aria-describedby')).toBe(message.id)
    await waitFor(() => expect(field).toHaveFocus())
    // The way out: another name, and restore in one request.
    fireEvent.change(field, { target: { value: 'Vodka (gammal)' } })
    fireEvent.click(screen.getByRole('button', { name: 'Byt namn och återställ' }))
    expect(await screen.findByText('Ingrediensen är återställd.')).toBeInTheDocument()
    expect(await bodyOf(patches(requests)[1])).toEqual({ name: 'Vodka (gammal)', archived: false })
    expect(await screen.findByRole('heading', { name: 'Vodka (gammal)' })).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('(Arkiverad)')).toBeNull())
  })

  it('shows another problem with archiving at the top and keeps the page as it was', async () => {
    serve({ name: 'Vodka', archived: false }, () => apiError(500, 'unknown'))
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Arkivera' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Något gick fel')
    expect(screen.getByRole('button', { name: 'Arkivera' })).toBeEnabled()
  })
})
