import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import StatusPage from './StatusPage'

function renderPage() {
  // retry: false makes a failed request show the error at once instead of retrying first.
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <StatusPage />
    </QueryClientProvider>,
  )
}

function fakeApi(response: Response | Error) {
  const fetchMock = vi.fn(async () => {
    if (response instanceof Error) throw response
    return response
  })
  vi.stubGlobal('fetch', fetchMock)
}

function jsonResponse(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200 })
}

describe('StatusPage', () => {
  beforeEach(async () => {
    await act(() => i18n.changeLanguage('sv'))
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a loading message first, then the status in Swedish', async () => {
    fakeApi(jsonResponse({ status: 'ok', database: true }))
    renderPage()
    expect(screen.getByText('Kontrollerar anslutningen …')).toBeInTheDocument()
    expect(await screen.findByText('Databasen fungerar.')).toBeInTheDocument()
    expect(screen.getByText('Programmet svarar.')).toBeInTheDocument()
  })

  it('shows the same status in English', async () => {
    await act(() => i18n.changeLanguage('en'))
    fakeApi(jsonResponse({ status: 'ok', database: true }))
    renderPage()
    expect(await screen.findByText('The database is working.')).toBeInTheDocument()
  })

  it('says so when the database is down', async () => {
    fakeApi(jsonResponse({ status: 'ok', database: false }))
    renderPage()
    expect(await screen.findByText('Databasen svarar inte just nu.')).toBeInTheDocument()
  })

  it('shows a plain-language error with a retry button when the server cannot be reached', async () => {
    fakeApi(new Error('network down'))
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi kan inte nå servern just nu.')
    expect(screen.getByRole('button', { name: 'Försök igen' })).toBeInTheDocument()
  })
})
