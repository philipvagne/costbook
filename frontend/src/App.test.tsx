import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, fakeApi, json, ME } from './test/fakeApi'
import { renderApp } from './test/renderApp'

const SIGNED_OUT = { 'GET /api/auth/me': () => apiError(401, 'not_signed_in') }
const SIGNED_IN = { 'GET /api/auth/me': () => json(ME) }

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('protected pages', () => {
  it('sends a signed-out visitor to the login page', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Logga in' })).toBeInTheDocument()
  })

  it('shows the start page and the email when signed in', async () => {
    fakeApi(SIGNED_IN)
    renderApp('/')
    expect(await screen.findByText('Välkommen! Vad heter ditt ställe?')).toBeInTheDocument()
    expect(screen.getByText('anna@example.com')).toBeInTheDocument()
  })

  it('shows a loading message while it checks', () => {
    fakeApi({ 'GET /api/auth/me': () => new Promise<Response>(() => {}) as never })
    renderApp('/')
    expect(screen.getByText('Kontrollerar inloggning …')).toBeInTheDocument()
  })

  it('shows an error with a retry button when the server cannot be reached', async () => {
    fakeApi({
      'GET /api/auth/me': () => {
        throw new Error('down')
      },
    })
    renderApp('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi kan inte nå servern')
    expect(screen.getByRole('button', { name: 'Försök igen' })).toBeInTheDocument()
  })

  it('shows a not-found page for unknown addresses', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/nonsense')
    expect(await screen.findByText('Sidan finns inte')).toBeInTheDocument()
  })
})

describe('login page', () => {
  function type(email: string) {
    fireEvent.change(screen.getByLabelText('E-postadress'), { target: { value: email } })
    fireEvent.click(screen.getByRole('button', { name: 'Skicka inloggningslänk' }))
  }

  it('sends the address and tells the person to check their email', async () => {
    const requests = fakeApi({
      ...SIGNED_OUT,
      'POST /api/auth/email/request': () => json({ status: 'accepted' }, 202),
    })
    renderApp('/login')
    fireEvent.change(await screen.findByLabelText('E-postadress'), {
      target: { value: 'anna@example.com' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Skicka inloggningslänk' }))
    expect(await screen.findByText('Kolla din e-post')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('anna@example.com')
    const post = requests.find((r) => r.method === 'POST')!
    expect(await post.json()).toEqual({ email: 'anna@example.com' })
  })

  it('shows a friendly message when the address is refused', async () => {
    fakeApi({
      ...SIGNED_OUT,
      'POST /api/auth/email/request': () => apiError(422, 'invalid_email'),
    })
    renderApp('/login')
    await screen.findByLabelText('E-postadress')
    type('anna@example.com')
    expect(await screen.findByRole('alert')).toHaveTextContent('ser inte ut som en e-postadress')
  })

  it('is shown in English after switching language', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/login')
    await screen.findByLabelText('E-postadress')
    fireEvent.click(screen.getByRole('button', { name: 'English' }))
    expect(await screen.findByLabelText('Email address')).toBeInTheDocument()
  })

  it('has a Google button that is a plain link to the API', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/login')
    const link = await screen.findByRole('link', { name: 'Logga in med Google' })
    expect(link).toHaveAttribute('href', '/api/auth/google/login')
  })

  it('explains in plain language when Google sign-in failed', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/login?error=google_failed')
    expect(await screen.findByRole('alert')).toHaveTextContent('Inloggningen med Google gick inte')
  })

  it('ignores unknown error values in the address', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/login?error=<b>hacked</b>')
    await screen.findByLabelText('E-postadress')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    // (the test's own address probe echoes the address; the page itself must not show it)
    expect(screen.getByRole('main')).not.toHaveTextContent('hacked')
  })

  it('sends someone who is already signed in to the start page', async () => {
    fakeApi(SIGNED_IN)
    renderApp('/login')
    expect(await screen.findByText('Välkommen! Vad heter ditt ställe?')).toBeInTheDocument()
  })
})

describe('verify page', () => {
  it('does not use the link until the button is pressed, then signs in', async () => {
    const requests = fakeApi({
      ...SIGNED_OUT,
      'POST /api/auth/email/verify': () => json(ME),
    })
    renderApp('/login/verify?token=secret-token')
    const button = await screen.findByRole('button', { name: 'Logga in' })
    expect(requests.filter((r) => r.method === 'POST')).toHaveLength(0)

    fireEvent.click(button)
    expect(await screen.findByText('Välkommen! Vad heter ditt ställe?')).toBeInTheDocument()
    const post = requests.find((r) => r.method === 'POST')!
    expect(await post.json()).toEqual({ token: 'secret-token' })
  })

  it('removes the token from the address after reading it, but can still sign in', async () => {
    const requests = fakeApi({
      ...SIGNED_OUT,
      'POST /api/auth/email/verify': () => json(ME),
    })
    renderApp('/login/verify?token=secret-token')
    await waitFor(() =>
      expect(screen.getByTestId('address')).toHaveTextContent(/^\/login\/verify$/),
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Logga in' }))
    await screen.findByText('Välkommen! Vad heter ditt ställe?')
    const post = requests.find((r) => r.method === 'POST')!
    expect(await post.json()).toEqual({ token: 'secret-token' })
  })

  it('explains an invalid or used link and offers a new one', async () => {
    fakeApi({
      ...SIGNED_OUT,
      'POST /api/auth/email/verify': () => apiError(400, 'invalid_login_link'),
    })
    renderApp('/login/verify?token=old')
    fireEvent.click(await screen.findByRole('button', { name: 'Logga in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Länken fungerar inte längre')
    expect(screen.getByRole('link', { name: 'Be om en ny länk' })).toBeInTheDocument()
  })

  it('shows the same message when the address has no token', async () => {
    fakeApi(SIGNED_OUT)
    renderApp('/login/verify')
    expect(await screen.findByRole('alert')).toHaveTextContent('Länken fungerar inte längre')
  })
})

describe('signing out', () => {
  it('sends the CSRF header and returns to the login page', async () => {
    const requests = fakeApi({
      ...SIGNED_IN,
      'POST /api/auth/logout': () => new Response(null, { status: 204 }),
    })
    renderApp('/')
    fireEvent.click(await screen.findByRole('button', { name: 'Logga ut' }))
    expect(await screen.findByRole('heading', { name: 'Logga in' })).toBeInTheDocument()
    const post = requests.find((r) => r.method === 'POST')!
    expect(post.headers.get('X-CSRF-Token')).toBe('csrf-123')
  })

  it('shows a message and asks who is signed in again if the sign-out is refused', async () => {
    const requests = fakeApi({
      ...SIGNED_IN,
      'POST /api/auth/logout': () => apiError(403, 'csrf_failed'),
    })
    renderApp('/')
    fireEvent.click(await screen.findByRole('button', { name: 'Logga ut' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Något har ändrats'))
    // Behaviour, not a count: after the refused logout, who-is-signed-in was asked again.
    await waitFor(() => {
      const logoutAt = requests.findIndex((r) => r.url.endsWith('/api/auth/logout'))
      expect(logoutAt).toBeGreaterThanOrEqual(0) // the logout request really happened
      const askedAfter = requests
        .slice(logoutAt + 1)
        .some((r) => r.method === 'GET' && r.url.endsWith('/api/auth/me'))
      expect(askedAfter).toBe(true)
    })
  })
})
