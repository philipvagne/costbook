import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, fakeApi, json, ME, ME_WITH_VENUE } from './test/fakeApi'
import { renderApp } from './test/renderApp'

const VENUE = { id: 'v1', name: 'Baren', role: 'owner' }

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('first venue', () => {
  it('sends a new person without a venue to the welcome page', async () => {
    fakeApi({ 'GET /api/auth/me': () => json(ME) })
    renderApp('/')
    expect(await screen.findByLabelText('Namn på stället')).toBeInTheDocument()
    expect(screen.getByTestId('address')).toHaveTextContent('/welcome')
  })

  it('sends a person who has a venue straight to it', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/v1': () => json(VENUE),
    })
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Baren' })).toBeInTheDocument()
    expect(screen.getByTestId('address')).toHaveTextContent('/v/v1')
  })

  it('creates the venue (with the CSRF header) and opens its page', async () => {
    let created = false
    const requests = fakeApi({
      'GET /api/auth/me': () => json(created ? ME_WITH_VENUE : ME),
      'POST /api/venues': () => {
        created = true
        return json(VENUE, 201)
      },
      'GET /api/venues/v1': () => json(VENUE),
    })
    renderApp('/welcome')
    fireEvent.change(await screen.findByLabelText('Namn på stället'), {
      target: { value: '  Baren  ' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Skapa' }))
    expect(await screen.findByRole('heading', { name: 'Baren' })).toBeInTheDocument()
    const post = requests.find((r) => r.method === 'POST')!
    expect(await post.json()).toEqual({ name: 'Baren' }) // spaces trimmed
    expect(post.headers.get('X-CSRF-Token')).toBe('csrf-123')
  })

  it('does not allow an empty name', async () => {
    fakeApi({ 'GET /api/auth/me': () => json(ME) })
    renderApp('/welcome')
    await screen.findByLabelText('Namn på stället')
    fireEvent.change(screen.getByLabelText('Namn på stället'), { target: { value: '   ' } })
    expect(screen.getByRole('button', { name: 'Skapa' })).toBeDisabled()
  })

  it('shows the API message when the name is refused', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME),
      'POST /api/venues': () => apiError(422, 'invalid_venue_name'),
    })
    renderApp('/welcome')
    fireEvent.change(await screen.findByLabelText('Namn på stället'), { target: { value: 'X' } })
    fireEvent.click(screen.getByRole('button', { name: 'Skapa' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('mellan 1 och 100 tecken')
    expect(screen.getByLabelText('Namn på stället')).toHaveValue('X') // nothing typed is lost
  })

  it('does not show the create form to someone who already has a venue', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/v1': () => json(VENUE),
    })
    renderApp('/welcome')
    expect(await screen.findByRole('heading', { name: 'Baren' })).toBeInTheDocument()
  })
})

describe('venue page', () => {
  it('says "not found" for a venue that is not yours, with a way back', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/other': () => apiError(404, 'not_found'),
    })
    renderApp('/v/other')
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi hittar inte det du letar efter')
    expect(screen.getByRole('link', { name: 'Till startsidan' })).toBeInTheDocument()
  })

  it('shows the same not-found page for a broken address (API answers 422)', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/not-an-id': () => apiError(422, 'invalid_request'),
    })
    renderApp('/v/not-an-id')
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi hittar inte det du letar efter')
    expect(screen.queryByText(/formuläret/)).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Till startsidan' })).toBeInTheDocument()
  })

  it('shows a loading message, and an error with a retry button if the server is down', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/v1': () => {
        throw new Error('down')
      },
    })
    renderApp('/v/v1')
    expect(await screen.findByText('Hämtar ditt ställe …')).toBeInTheDocument()
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent('Vi kan inte nå servern'),
    )
    expect(screen.getByRole('button', { name: 'Försök igen' })).toBeInTheDocument()
  })
})
