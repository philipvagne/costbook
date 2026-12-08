import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, fakeApi, ingredient, json, ME_WITH_VENUE, UNITS } from './test/fakeApi'
import { renderApp } from './test/renderApp'

// "Create <name> as a new ingredient", right under the ingredient box of a line.

const BASE = '/api/venues/v1/invoices'
const INGREDIENTS = '/api/venues/v1/ingredients'
const SLOW = { timeout: 4000 } // longer than the 500 ms pause before the automatic check
let ended = false
let list: ReturnType<typeof ingredient>[] = []

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
  ended = false
  list = [
    ingredient('Läsk', { id: 'cola', unit_family: 'volume' }),
    ingredient('Mjöl', { id: 'flour', unit_family: 'weight' }),
    ingredient('Gammal', { id: 'old', unit_family: 'volume', archived: true }),
  ]
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const CHECKED = {
  total_ex_moms: '100',
  total_given: false,
  lines_sum: '100',
  difference: '0',
  mismatch: false,
  to_pay_difference: null,
  moms_from_lines: null,
  moms_difference: null,
  lines: [],
  warnings: [],
  will_create: [],
}

function serve(extra: Record<string, (r: Request) => Response | Promise<Response>> = {}) {
  return fakeApi({
    'GET /api/auth/me': () => (ended ? apiError(401, 'not_signed_in') : json(ME_WITH_VENUE)),
    'GET /api/units': () => json(UNITS),
    'GET /api/venues/v1/settings': () => json({ auto_add_ingredients: false, can_change: true }),
    [`GET ${INGREDIENTS}`]: () => json(list),
    [`POST ${INGREDIENTS}`]: async (request) => {
      const body = await request.clone().json() // a copy: tests read the request too
      const made = ingredient(body.name, { id: `new-${body.name}`, unit_family: body.unit_family })
      list = [...list, made]
      return json(made, 201)
    },
    [`POST ${BASE}/check`]: () => json(CHECKED),
    ...extra,
  })
}
const created = (requests: Request[]) =>
  requests.filter((r) => r.method === 'POST' && new URL(r.url).pathname === INGREDIENTS)

const group = (name: string) => within(screen.getByRole('group', { name }))
const box = (n = 1) => group(`Rad ${n}`).getByLabelText('Ingrediens')
const typeIn = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } })
const create = (name: string) =>
  screen.getByRole('button', { name: `Skapa "${name}" som ny ingrediens` })
const queryCreate = () => screen.queryByRole('button', { name: /som ny ingrediens/ })

async function open() {
  renderApp('/v/v1/invoices/new')
  await screen.findByLabelText('Leverantör')
}
// Types a name and leaves the box.
function leaveWith(text: string, n = 1) {
  typeIn(box(n), text)
  fireEvent.blur(box(n))
}

describe('quick-add of an ingredient from an invoice line', () => {
  it('shows no button for a name that matches (case, å/ä/ö and spaces do not matter)', async () => {
    serve()
    await open()
    for (const text of ['läsk', '  LÄSK ', 'MJÖL', 'mjöl']) {
      leaveWith(text)
      expect(queryCreate()).not.toBeInTheDocument()
    }
    leaveWith('Mjöl   Special')
    expect(queryCreate()).toBeInTheDocument() // an extra word is a different name
  })

  it('treats two spaces inside a name like the API does (one space)', async () => {
    list.push(ingredient('Ljus Lager', { id: 'lager' }))
    serve()
    await open()
    leaveWith('ljus   lager')
    expect(queryCreate()).not.toBeInTheDocument()
  })

  it('appears only after the box is left, and goes away again while typing', async () => {
    serve()
    await open()
    typeIn(box(), 'Sirap')
    expect(queryCreate()).not.toBeInTheDocument() // still typing
    fireEvent.blur(box())
    expect(create('Sirap')).toBeInTheDocument()
    typeIn(box(), 'Sirap fl') // typing again
    expect(queryCreate()).not.toBeInTheDocument()
    fireEvent.blur(box())
    expect(create('Sirap fl')).toBeInTheDocument()
  })

  it('takes the kind from the unit on the line and sends no price', async () => {
    const requests = serve()
    await open()
    for (const [unit, family] of [
      ['cl', 'volume'],
      ['kg', 'weight'],
      ['piece', 'count'],
    ]) {
      leaveWith(`Ny ${unit}`)
      typeIn(group('Rad 1').getByLabelText('Enhet'), unit)
      fireEvent.click(create(`Ny ${unit}`))
      await waitFor(() => expect(created(requests).length).toBeGreaterThan(0))
      const body = await created(requests).at(-1)!.json()
      expect(body).toEqual({ name: `Ny ${unit}`, unit_family: family }) // no first_price
      expect(created(requests).at(-1)!.headers.get('X-CSRF-Token')).toBe('csrf-123')
      // a fresh line for the next round
      await waitFor(() => expect(box()).toHaveValue(`Ny ${unit}`))
      typeIn(box(), '')
    }
  })

  it('lets the person change the name in the same spot before the click', async () => {
    const requests = serve()
    await open()
    leaveWith('sirap')
    typeIn(screen.getByLabelText('Namn på den nya ingrediensen'), 'Sirap 1 l')
    fireEvent.click(create('Sirap 1 l'))
    await waitFor(() => expect(box()).toHaveValue('Sirap 1 l'))
    expect((await created(requests)[0].json()).name).toBe('Sirap 1 l')
  })

  it('links the line, refreshes the list, checks as usual and loses nothing typed', async () => {
    const requests = serve()
    await open()
    typeIn(screen.getByLabelText('Leverantör'), 'Grossisten')
    typeIn(group('Rad 1').getByLabelText('Antal förpackningar'), '6')
    typeIn(group('Rad 1').getByLabelText('Storlek per förpackning'), '1')
    typeIn(group('Rad 1').getByLabelText(/Radens belopp/), '100')
    typeIn(group('Rad 1').getByLabelText('Enhet'), 'l')
    leaveWith('Sirap')
    fireEvent.click(create('Sirap'))
    await waitFor(() => expect(queryCreate()).not.toBeInTheDocument())
    expect(box()).toHaveValue('Sirap')
    expect(document.querySelector('#ingredient-names option[value="Sirap"]')).not.toBeNull()
    expect(screen.getByLabelText('Leverantör')).toHaveValue('Grossisten')
    expect(group('Rad 1').getByLabelText('Antal förpackningar')).toHaveValue('6')
    expect(group('Rad 1').getByLabelText('Enhet')).toHaveValue('l') // volume, kept
    // no error is shown for the line any more, and the automatic check sends it with the new id
    expect(screen.queryByText('Välj en ingrediens')).not.toBeInTheDocument()
    await waitFor(
      () => expect(requests.filter((r) => r.url.endsWith('/invoices/check'))).not.toHaveLength(0),
      SLOW,
    )
    const body = await requests
      .filter((r) => r.url.endsWith('/invoices/check'))
      .at(-1)!
      .json()
    expect(body.lines[0]).toMatchObject({ ingredient_id: 'new-Sirap', pack_unit: 'l' })
    expect(requests.some((r) => r.url.includes('/prices'))).toBe(false) // never a price
  })

  it('links other lines typed with the same name by themselves', async () => {
    const requests = serve()
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Lägg till rad' }))
    typeIn(screen.getByLabelText('Leverantör'), 'Grossisten')
    for (const n of [1, 2]) {
      typeIn(group(`Rad ${n}`).getByLabelText('Antal förpackningar'), '6')
      typeIn(group(`Rad ${n}`).getByLabelText('Storlek per förpackning'), '1')
      typeIn(group(`Rad ${n}`).getByLabelText(/Radens belopp/), '50')
    }
    leaveWith('Sirap', 1)
    leaveWith('sirap', 2)
    fireEvent.click(
      within(
        group('Rad 1').getByLabelText('Namn på den nya ingrediensen').closest('div')!
          .parentElement!,
      ).getByRole('button'),
    )
    await waitFor(() => expect(queryCreate()).not.toBeInTheDocument())
    expect(created(requests)).toHaveLength(1)
    await waitFor(
      () => expect(requests.filter((r) => r.url.endsWith('/invoices/check'))).not.toHaveLength(0),
      SLOW,
    )
    const body = await requests
      .filter((r) => r.url.endsWith('/invoices/check'))
      .at(-1)!
      .json()
    expect(body.lines.map((l: { ingredient_id: string }) => l.ingredient_id)).toEqual([
      'new-Sirap',
      'new-Sirap',
    ])
  })

  it('does not save the invoice when Enter is pressed in the name box', async () => {
    const requests = serve({ [`POST ${BASE}`]: () => json({ id: 'x' }, 201) })
    await open()
    leaveWith('Sirap')
    fireEvent.keyDown(screen.getByLabelText('Namn på den nya ingrediensen'), { key: 'Enter' })
    await waitFor(() => expect(created(requests)).toHaveLength(1))
    expect(requests.filter((r) => r.method === 'POST' && r.url.endsWith(BASE))).toHaveLength(0)
  })

  it('says it in a friendly way when the name exists, and creates nothing twice', async () => {
    const requests = serve({
      [`POST ${INGREDIENTS}`]: () => apiError(409, 'duplicate_ingredient_name'),
    })
    await open()
    leaveWith('Sirap')
    fireEvent.click(create('Sirap'))
    expect(
      await screen.findByText('Du har redan en ingrediens med det namnet.'),
    ).toBeInTheDocument()
    expect(box()).toHaveValue('Sirap') // the line is untouched
    expect(created(requests)).toHaveLength(1)
    typeIn(screen.getByLabelText('Namn på den nya ingrediensen'), 'Sirap 2')
    expect(screen.queryByText('Du har redan en ingrediens med det namnet.')).not.toBeInTheDocument()
  })

  it('says so, and offers no button, when an ARCHIVED ingredient has that name', async () => {
    const requests = serve()
    await open()
    leaveWith('gammal')
    expect(screen.getByText(/arkiverad ingrediens som heter "Gammal"/)).toBeInTheDocument()
    expect(queryCreate()).not.toBeInTheDocument()
    expect(created(requests)).toHaveLength(0)
    // and an archived name is never offered in the name list
    expect(document.querySelector('#ingredient-names option[value="Gammal"]')).toBeNull()
  })

  it('sends only one request when the button is pressed twice', async () => {
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => (release = resolve))
    const requests = serve({
      [`POST ${INGREDIENTS}`]: async () => {
        await held
        return json(ingredient('Sirap', { id: 'new-Sirap' }), 201)
      },
    })
    await open()
    leaveWith('Sirap')
    const button = create('Sirap')
    fireEvent.click(button)
    fireEvent.click(button)
    release()
    await waitFor(() => expect(created(requests)).toHaveLength(1))
  })

  it('has no section at the bottom of the page any more', async () => {
    serve()
    await open()
    expect(screen.queryByText('Saknas en ingrediens?')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Ny ingrediens' })).not.toBeInTheDocument()
  })

  it('goes to the login screen when the session has ended', async () => {
    serve({
      [`POST ${INGREDIENTS}`]: () => {
        ended = true
        return apiError(401, 'not_signed_in')
      },
    })
    await open()
    leaveWith('Sirap')
    fireEvent.click(create('Sirap'))
    expect(await screen.findByLabelText('E-postadress', {}, SLOW)).toBeInTheDocument()
  })
})
