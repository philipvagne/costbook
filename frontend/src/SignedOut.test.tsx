import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import type { QueryClient } from '@tanstack/react-query'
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
const NOT_SIGNED_IN = () => apiError(401, 'not_signed_in')

// Every call of the ingredient pages, answered like the real API: fine while the session lives,
// 401 for everything once it has ended. `endsOn` is the one call that finds out.
function serve(endsOn: string, archived = false) {
  let signedIn = true
  const ok = (key: string, answer: () => Response) => () => {
    if (key === endsOn) signedIn = false
    return signedIn ? answer() : NOT_SIGNED_IN()
  }
  const rows = [priceRow('p1', '2026-06-01')]
  fakeApi({
    'GET /api/auth/me': () => (signedIn ? json(ME_WITH_VENUE) : NOT_SIGNED_IN()),
    'GET /api/units': () => (signedIn ? json(UNITS) : NOT_SIGNED_IN()),
    'GET /api/venues/v1/ingredients': ok('LIST', () => json([ingredient('Vodka', { archived })])),
    [`GET ${PATH}`]: ok('DETAIL', () => json(detail('Vodka', rows, { archived }))),
    [`POST ${PATH}/prices`]: ok('ADD', () => json({}, 201)),
    [`DELETE ${PATH}/prices/p1`]: ok('DELETE', () => new Response(null, { status: 204 })),
    [`PATCH ${PATH}`]: ok('PATCH', () => json(detail('Vodka', rows, { archived }))),
  })
}

async function expectLoginPageAndEmptyCache(client: QueryClient) {
  expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
  await waitFor(() => {
    const withData = client
      .getQueryCache()
      .getAll()
      .filter((q) => q.queryKey[0] !== 'me' && q.state.data !== undefined)
    expect(withData).toEqual([])
  })
}

const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

describe('a ended session on every ingredient call', () => {
  it('the ingredient page itself', async () => {
    serve('DETAIL')
    const { client } = renderApp('/v/v1/ingredients/id-Vodka')
    await expectLoginPageAndEmptyCache(client)
  })

  it('the list with archived ones', async () => {
    serve('LIST')
    const { client } = renderApp('/v/v1/ingredients?archived=1')
    await expectLoginPageAndEmptyCache(client)
  })

  it('adding a price', async () => {
    serve('ADD')
    const { client } = renderApp('/v/v1/ingredients/id-Vodka')
    fireEvent.change(await screen.findByLabelText('Vad kostade det? (kr, utan moms)'), {
      target: { value: '312' },
    })
    fireEvent.change(screen.getByLabelText('Antal förpackningar'), { target: { value: '1' } })
    fireEvent.change(screen.getByLabelText('Storlek på en förpackning'), {
      target: { value: '70' },
    })
    click('Spara')
    await expectLoginPageAndEmptyCache(client)
  })

  it('deleting a price', async () => {
    serve('DELETE')
    const { client } = renderApp('/v/v1/ingredients/id-Vodka')
    await screen.findByRole('heading', { name: 'Prishistorik (utan moms)' })
    fireEvent.click(screen.getByRole('button', { name: /^Ta bort priset från 2026-06-01/ }))
    click('Ja, ta bort')
    await expectLoginPageAndEmptyCache(client)
  })

  it('renaming', async () => {
    serve('PATCH')
    const { client } = renderApp('/v/v1/ingredients/id-Vodka')
    await screen.findByRole('button', { name: 'Byt namn' })
    click('Byt namn')
    fireEvent.change(screen.getByLabelText('Namn'), { target: { value: 'Smirnoff' } })
    click('Spara namn')
    await expectLoginPageAndEmptyCache(client)
  })

  it('archiving', async () => {
    serve('PATCH')
    const { client } = renderApp('/v/v1/ingredients/id-Vodka')
    await screen.findByRole('button', { name: 'Arkivera' })
    click('Arkivera')
    await expectLoginPageAndEmptyCache(client)
  })

  it('restoring', async () => {
    serve('PATCH', true)
    const { client } = renderApp('/v/v1/ingredients/id-Vodka')
    await screen.findByRole('button', { name: 'Återställ' })
    click('Återställ')
    await expectLoginPageAndEmptyCache(client)
  })
})
