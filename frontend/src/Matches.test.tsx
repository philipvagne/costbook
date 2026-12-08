import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, fakeApi, ingredient, json, ME_WITH_VENUE, UNITS } from './test/fakeApi'
import { renderApp } from './test/renderApp'

let ended = false
const NOT_SIGNED_IN = () => {
  ended = true
  return apiError(401, 'not_signed_in')
}

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
  ended = false
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const SUGGEST = '/api/venues/v1/invoices/suggest'
const MATCHES = '/api/venues/v1/match-memory'
const COLA = ingredient('Läsk', { id: 'cola', unit_family: 'volume' })
const FLOUR = ingredient('Mjöl', { id: 'flour', unit_family: 'weight' })

type Answer = (r: Request) => Response | Promise<Response>

function serve(extra: Record<string, Answer> = {}) {
  return fakeApi({
    'GET /api/auth/me': () => (ended ? apiError(401, 'not_signed_in') : json(ME_WITH_VENUE)),
    'GET /api/units': () => json(UNITS),
    'GET /api/venues/v1/settings': () => json({ auto_add_ingredients: false, can_change: true }),
    'GET /api/venues/v1/ingredients': () => json([COLA, FLOUR]),
    ...extra,
  })
}

const answerWith =
  (kind: string, source: string, name: string | null = null) =>
  () =>
    json({
      suggestions: [
        {
          kind,
          source,
          ingredient:
            name === null
              ? null
              : { id: name === 'Läsk' ? 'cola' : 'flour', name, archived: false },
        },
      ],
    })

const group = (name: string) => within(screen.getByRole('group', { name }))
const typeIn = (name: string, label: string | RegExp, value: string) =>
  fireEvent.change(group(name).getByLabelText(label), { target: { value } })
const leaveText = (name: string) => fireEvent.blur(group(name).getByLabelText('Text på raden'))
const kindOf = () => group('Övrig rad 1').getByLabelText('Typ av rad')
const posts = (requests: Request[]) =>
  requests.filter((r) => r.method === 'POST' && new URL(r.url).pathname === SUGGEST)

// The screen with one "other line" added, which is where the kind is suggested.
async function openWithOther() {
  renderApp('/v/v1/invoices/new')
  await screen.findByLabelText('Leverantör')
  fireEvent.click(screen.getByRole('button', { name: 'Lägg till övrig rad' }))
}

describe('suggestions while typing an other line', () => {
  it('fills in the kind from the word lists when the person leaves the text box', async () => {
    serve({ [`POST ${SUGGEST}`]: answerWith('pant', 'words') })
    await openWithOther()
    typeIn('Övrig rad 1', 'Text på raden', 'Returpant')
    leaveText('Övrig rad 1')
    await waitFor(() => expect(kindOf()).toHaveValue('pant'))
    expect(screen.getByText(/Föreslagen utifrån texten/)).toBeInTheDocument()
  })

  it('sends only the one text, trimmed, with the CSRF header', async () => {
    const requests = serve({ [`POST ${SUGGEST}`]: answerWith('other', 'default') })
    await openWithOther()
    typeIn('Övrig rad 1', 'Text på raden', '  Okänd rad ')
    leaveText('Övrig rad 1')
    await waitFor(() => expect(posts(requests)).toHaveLength(1))
    expect(await posts(requests)[0].json()).toEqual({ texts: ['Okänd rad'] })
    expect(posts(requests)[0].headers.get('X-CSRF-Token')).toBe('csrf-123')
  })

  it('leaves the kind alone when nothing matched ("default")', async () => {
    const requests = serve({ [`POST ${SUGGEST}`]: answerWith('other', 'default') })
    await openWithOther()
    typeIn('Övrig rad 1', 'Text på raden', 'Okänd rad')
    leaveText('Övrig rad 1')
    await waitFor(() => expect(posts(requests)).toHaveLength(1))
    await act(async () => {})
    expect(kindOf()).toHaveValue('other')
  })

  it('never overwrites what the person chose', async () => {
    const requests = serve({ [`POST ${SUGGEST}`]: answerWith('pant', 'words') })
    await openWithOther()
    typeIn('Övrig rad 1', 'Typ av rad', 'freight') // the person decides first
    typeIn('Övrig rad 1', 'Text på raden', 'Returpant')
    leaveText('Övrig rad 1')
    await act(async () => {})
    expect(posts(requests)).toHaveLength(0) // not even asked
    expect(kindOf()).toHaveValue('freight')
  })

  it('ignores an answer that arrives after the person chose the kind', async () => {
    let release: () => void = () => {}
    const slow = new Promise<void>((resolve) => (release = resolve))
    serve({
      [`POST ${SUGGEST}`]: async () => {
        await slow
        return answerWith('pant', 'words')()
      },
    })
    await openWithOther()
    typeIn('Övrig rad 1', 'Text på raden', 'Returpant')
    leaveText('Övrig rad 1')
    typeIn('Övrig rad 1', 'Typ av rad', 'discount') // decided while the answer is on its way
    release()
    await act(async () => {})
    expect(kindOf()).toHaveValue('discount')
  })

  it('takes back an old suggestion when the edited text matches nothing', async () => {
    let answer = answerWith('pant', 'words')
    serve({ [`POST ${SUGGEST}`]: () => answer() })
    await openWithOther()
    typeIn('Övrig rad 1', 'Text på raden', 'Returpant')
    leaveText('Övrig rad 1')
    await waitFor(() => expect(kindOf()).toHaveValue('pant'))
    answer = answerWith('other', 'default')
    typeIn('Övrig rad 1', 'Text på raden', 'Banan lådor')
    leaveText('Övrig rad 1')
    await waitFor(() => expect(kindOf()).toHaveValue('other'))
    expect(screen.queryByText(/Föreslagen utifrån texten/)).not.toBeInTheDocument()
  })

  it('does nothing for an empty text, and quietly survives a failing answer', async () => {
    const requests = serve({ [`POST ${SUGGEST}`]: () => apiError(500, 'boom') })
    await openWithOther()
    leaveText('Övrig rad 1')
    await act(async () => {})
    expect(posts(requests)).toHaveLength(0)
    typeIn('Övrig rad 1', 'Text på raden', 'Returpant')
    leaveText('Övrig rad 1')
    await waitFor(() => expect(posts(requests)).toHaveLength(1))
    await act(async () => {})
    expect(kindOf()).toHaveValue('other')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('a remembered text on an ingredient line', () => {
  async function open() {
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
  }

  it('fills in the ingredient and a unit that fits, when none is chosen yet', async () => {
    serve({ [`POST ${SUGGEST}`]: answerWith('ingredient', 'memory', 'Mjöl') })
    await open()
    typeIn('Rad 1', 'Text på raden', 'Vetemjöl 5kg')
    leaveText('Rad 1')
    await waitFor(() => expect(group('Rad 1').getByLabelText('Ingrediens')).toHaveValue('Mjöl'))
    expect(group('Rad 1').getByLabelText('Enhet')).toHaveValue('kg') // cl does not fit weight
  })

  it('does not replace an ingredient the person already chose', async () => {
    const requests = serve({ [`POST ${SUGGEST}`]: answerWith('ingredient', 'memory', 'Mjöl') })
    await open()
    typeIn('Rad 1', 'Ingrediens', 'Läsk')
    typeIn('Rad 1', 'Text på raden', 'Vetemjöl 5kg')
    leaveText('Rad 1')
    await act(async () => {})
    expect(posts(requests)).toHaveLength(0)
    expect(group('Rad 1').getByLabelText('Ingrediens')).toHaveValue('Läsk')
  })

  it('fills in nothing when the remembered ingredient is archived or gone', async () => {
    serve({ [`POST ${SUGGEST}`]: answerWith('ingredient', 'memory') })
    await open()
    typeIn('Rad 1', 'Text på raden', 'Läsk 33cl')
    leaveText('Rad 1')
    await act(async () => {})
    expect(group('Rad 1').getByLabelText('Ingrediens')).toHaveValue('')
  })
})

const MATCH = {
  id: 'm1',
  text: 'pant 24x33cl',
  kind: 'pant',
  ingredient: null,
  updated_at: '2026-06-10T10:00:00Z',
}
const MATCH_WITH_INGREDIENT = {
  id: 'm2',
  text: 'ljus lager 24x33cl brk',
  kind: 'ingredient',
  ingredient: { id: 'cola', name: 'Läsk', archived: true },
  updated_at: '2026-06-09T10:00:00Z',
}

describe('the memory screen', () => {
  it('lists what was learned, with the ingredient and an archived tag', async () => {
    serve({ [`GET ${MATCHES}`]: () => json([MATCH, MATCH_WITH_INGREDIENT]) })
    renderApp('/v/v1/invoices/matches')
    expect(await screen.findByText('pant 24x33cl')).toBeInTheDocument()
    expect(screen.getByText('Läsk (arkiverad)')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^Glöm/ })).toHaveLength(2)
  })

  it('says what to do when nothing is learned yet', async () => {
    serve({ [`GET ${MATCHES}`]: () => json([]) })
    renderApp('/v/v1/invoices/matches')
    expect(await screen.findByText(/Inget sparat än/)).toBeInTheDocument()
  })

  it('shows a retry when loading fails', async () => {
    serve({ [`GET ${MATCHES}`]: () => apiError(500, 'boom') })
    renderApp('/v/v1/invoices/matches')
    expect(await screen.findByRole('button', { name: 'Försök igen' })).toBeInTheDocument()
  })

  it('forgets one match and shows the list as the API now has it', async () => {
    let rows = [MATCH, MATCH_WITH_INGREDIENT]
    const requests = serve({
      [`GET ${MATCHES}`]: () => json(rows),
      [`DELETE ${MATCHES}/m1`]: () => {
        rows = [MATCH_WITH_INGREDIENT]
        return new Response(null, { status: 204 })
      },
    })
    renderApp('/v/v1/invoices/matches')
    fireEvent.click(await screen.findByRole('button', { name: 'Glöm "pant 24x33cl"' }))
    expect(await screen.findByText('Glömde "pant 24x33cl".')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('pant 24x33cl')).not.toBeInTheDocument())
    expect(requests.filter((r) => r.method === 'DELETE')).toHaveLength(1)
    expect(requests.find((r) => r.method === 'DELETE')?.headers.get('X-CSRF-Token')).toBe(
      'csrf-123',
    )
  })

  it('is linked from the invoice list', async () => {
    serve({ 'GET /api/venues/v1/invoices': () => json([]) })
    renderApp('/v/v1/invoices')
    const link = await screen.findByRole('link', { name: 'Det appen har lärt sig' })
    expect(link).toHaveAttribute('href', '/v/v1/invoices/matches')
  })
})

describe('a session that ended on every new call', () => {
  const expectLogin = async () =>
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()

  it('the memory list', async () => {
    serve({ [`GET ${MATCHES}`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices/matches')
    await expectLogin()
  })

  it('forgetting', async () => {
    serve({ [`GET ${MATCHES}`]: () => json([MATCH]), [`DELETE ${MATCHES}/m1`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices/matches')
    fireEvent.click(await screen.findByRole('button', { name: /^Glöm/ }))
    await expectLogin()
  })

  it('a suggestion', async () => {
    serve({ [`POST ${SUGGEST}`]: NOT_SIGNED_IN })
    await openWithOther()
    typeIn('Övrig rad 1', 'Text på raden', 'Returpant')
    leaveText('Övrig rad 1')
    await expectLogin()
  })
})
