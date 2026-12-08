import { act, cleanup, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from './api/queryClient'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, fakeApi, json, ME_WITH_VENUE } from './test/fakeApi'
import { renderApp } from './test/renderApp'

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('not signed in', () => {
  it('asks who is signed in exactly once when nobody is', async () => {
    const requests = fakeApi({ 'GET /api/auth/me': () => apiError(401, 'not_signed_in') })
    // The normal settings (retries on), as in the real app.
    renderApp('/', createQueryClient())
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 100)) // time for any wrong repeat
    expect(requests.filter((r) => new URL(r.url).pathname === '/api/auth/me')).toHaveLength(1)
  })

  it('never repeats the "who am I" request when that request itself fails with this code', async () => {
    // Not what the real API does (it answers 401, which fetchMe turns into "nobody"), but
    // the rule must not loop even then.
    const requests = fakeApi({ 'GET /api/auth/me': () => apiError(500, 'not_signed_in') })
    renderApp('/', createQueryClient())
    await screen.findByRole('alert')
    await new Promise((resolve) => setTimeout(resolve, 100))
    expect(requests).toHaveLength(1)
  })

  it('forgets everything cached and goes to the login page when a request says not signed in', async () => {
    let signedIn = true
    const requests = fakeApi({
      'GET /api/auth/me': () => (signedIn ? json(ME_WITH_VENUE) : apiError(401, 'not_signed_in')),
      'GET /api/venues/v1': () => {
        signedIn = false // the session ended
        return apiError(401, 'not_signed_in')
      },
    })
    const { client } = renderApp('/v/v1')
    client.setQueryData(['ingredients', 'v1'], [{ id: 'old' }]) // data of the old session
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
    await waitFor(() =>
      expect(
        client
          .getQueryCache()
          .getAll()
          .map((q) => q.queryKey[0]),
      ).toEqual(['me']),
    )
    expect(client.getQueryData(['ingredients', 'v1'])).toBeUndefined()
    // No loop: the number of "who am I" requests is small and stops growing. (The login page
    // mounting on the refreshed answer is one of them.)
    const asked = () => requests.filter((r) => new URL(r.url).pathname === '/api/auth/me').length
    const before = asked()
    await new Promise((resolve) => setTimeout(resolve, 100))
    expect(asked()).toBe(before)
    expect(before).toBeLessThanOrEqual(3)
  })

  it('clears the whole cache when signing out', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/venues/v1': () => json({ id: 'v1', name: 'Baren', role: 'owner' }),
      'POST /api/auth/logout': () => new Response(null, { status: 204 }),
    })
    const { client } = renderApp('/v/v1')
    await screen.findByRole('heading', { name: 'Baren' })
    client.setQueryData(['ingredients', 'v1'], [{ id: 'old' }])
    await act(async () => screen.getByRole('button', { name: 'Logga ut' }).click())
    await waitFor(() =>
      expect(
        client
          .getQueryCache()
          .getAll()
          .map((q) => q.queryKey[0]),
      ).toEqual(['me']),
    )
    expect(client.getQueryData(['me'])).toBeNull()
  })
})
