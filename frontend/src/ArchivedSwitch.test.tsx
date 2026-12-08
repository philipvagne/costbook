import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { detail, fakeApi, ingredient, json, ME_WITH_VENUE, UNITS } from './test/fakeApi'
import { renderApp } from './test/renderApp'

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// The list answers like the real API: archived ones only when asked for.
function serve() {
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json(UNITS),
    'GET /api/venues/v1/ingredients': (request) => {
      const withArchived = new URL(request.url).searchParams.get('include_archived') === 'true'
      return json([
        ingredient('Vodka'),
        ...(withArchived ? [ingredient('Gammal gin', { id: 'gin', archived: true })] : []),
      ])
    },
    'GET /api/venues/v1/ingredients/gin': () =>
      json(detail('Gammal gin', [], { id: 'gin', archived: true })),
  })
}

const listRequests = (requests: Request[]) =>
  requests.filter((r) => new URL(r.url).pathname === '/api/venues/v1/ingredients')

describe('show archived', () => {
  it('is off by default: archived ingredients are not asked for and not shown', async () => {
    const requests = serve()
    renderApp('/v/v1/ingredients')
    await screen.findByText('Vodka')
    expect(screen.getByLabelText('Visa arkiverade')).not.toBeChecked()
    expect(screen.queryByText('Gammal gin')).toBeNull()
    expect(new URL(listRequests(requests)[0].url).searchParams.get('include_archived')).toBe(
      'false',
    )
  })

  it('turns on from the address, and shows archived rows dimmed with a tag', async () => {
    const requests = serve()
    renderApp('/v/v1/ingredients?archived=1')
    const row = (await screen.findByText('Gammal gin')).closest('li')!
    expect(screen.getByLabelText('Visa arkiverade')).toBeChecked()
    expect(row).toHaveTextContent('Arkiverad')
    expect(screen.getByText('Vodka').closest('li')).not.toHaveTextContent('Arkiverad')
    expect(new URL(listRequests(requests)[0].url).searchParams.get('include_archived')).toBe('true')
  })

  it('writes the switch into the address when it is clicked, and back out again', async () => {
    serve()
    renderApp('/v/v1/ingredients')
    await screen.findByText('Vodka')
    fireEvent.click(screen.getByLabelText('Visa arkiverade'))
    expect(await screen.findByText('Gammal gin')).toBeInTheDocument()
    expect(screen.getByTestId('address')).toHaveTextContent('/v/v1/ingredients?archived=1')
    fireEvent.click(screen.getByLabelText('Visa arkiverade'))
    await waitFor(() => expect(screen.queryByText('Gammal gin')).toBeNull())
    expect(screen.getByTestId('address')).toHaveTextContent(/^\/v\/v1\/ingredients$/)
  })

  it('keeps what was typed in the form when the switch is flipped', async () => {
    serve()
    renderApp('/v/v1/ingredients')
    await screen.findByText('Vodka')
    fireEvent.click(screen.getByRole('button', { name: 'Ny ingrediens' }))
    fireEvent.change(screen.getByLabelText('Namn'), { target: { value: 'Rom' } })
    fireEvent.click(screen.getByLabelText('Visa arkiverade'))
    await screen.findByText('Gammal gin')
    expect(screen.getByLabelText('Namn')).toHaveValue('Rom')
  })

  it('is kept by the back link from an archived ingredient', async () => {
    serve()
    renderApp('/v/v1/ingredients?archived=1')
    fireEvent.click(await screen.findByRole('link', { name: 'Gammal gin' }))
    fireEvent.click(await screen.findByRole('link', { name: 'Tillbaka till ingredienser' }))
    expect(await screen.findByText('Gammal gin')).toBeInTheDocument()
    expect(screen.getByLabelText('Visa arkiverade')).toBeChecked()
  })

  it('speaks English in English', async () => {
    await act(() => i18n.changeLanguage('en'))
    serve()
    renderApp('/v/v1/ingredients?archived=1')
    const row = (await screen.findByText('Gammal gin')).closest('li')!
    expect(row).toHaveTextContent('Archived')
    expect(screen.getByLabelText('Show archived')).toBeChecked()
  })
})
