import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { apiError, detail, fakeApi, ingredient, json, ME_WITH_VENUE, UNITS } from './test/fakeApi'
import { renderApp } from './test/renderApp'

// M3.4b: the venue setting "add new ingredients automatically", the screen when it is on, and
// where an ingredient made that way is tagged.

const SETTINGS = '/api/venues/v1/settings'
const BASE = '/api/venues/v1/invoices'
const SLOW = { timeout: 4000 } // longer than the 500 ms pause before the automatic check
let ended = false
let autoAdd = false
let mayChange = true

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken(null)
  ended = false
  autoAdd = false
  mayChange = true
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
    'GET /api/venues/v1/ingredients': () =>
      json([
        ingredient('Läsk', { id: 'cola', unit_family: 'volume' }),
        ingredient('Gammal', { id: 'old', archived: true }),
      ]),
    [`GET ${SETTINGS}`]: () => json({ auto_add_ingredients: autoAdd, can_change: mayChange }),
    [`PUT ${SETTINGS}`]: async (request) => {
      autoAdd = (await request.clone().json()).auto_add_ingredients
      return json({ auto_add_ingredients: autoAdd, can_change: mayChange })
    },
    [`POST ${BASE}/check`]: () => json(CHECKED),
    ...extra,
  })
}
const sent = (requests: Request[], key: string) =>
  requests.filter((r) => `${r.method} ${new URL(r.url).pathname}` === key)
const group = (name: string) => within(screen.getByRole('group', { name }))
const type = (label: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
const typeIn = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } })

describe('the settings page', () => {
  it('shows the setting off to begin with, and an owner can turn it on and off', async () => {
    const requests = serve()
    renderApp('/v/v1/settings')
    const box = await screen.findByLabelText(/Lägg till nya ingredienser automatiskt från fakturor/)
    expect(box).not.toBeChecked()
    fireEvent.click(box)
    expect(await screen.findByText(/Nya ingredienser läggs till automatiskt/)).toBeInTheDocument()
    expect(box).toBeChecked()
    const [put] = sent(requests, `PUT ${SETTINGS}`)
    expect(put.headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(await put.json()).toEqual({ auto_add_ingredients: true })
    fireEvent.click(box)
    expect(await screen.findByText(/läggs inte till automatiskt/)).toBeInTheDocument()
    expect(box).not.toBeChecked()
  })

  it('sends one request when the box is clicked twice at once', async () => {
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => (release = resolve))
    const requests = serve({
      [`PUT ${SETTINGS}`]: async () => {
        await held
        return json({ auto_add_ingredients: true, can_change: true })
      },
    })
    renderApp('/v/v1/settings')
    const box = await screen.findByLabelText(/automatiskt från fakturor/)
    fireEvent.click(box)
    fireEvent.click(box)
    release()
    await waitFor(() => expect(sent(requests, `PUT ${SETTINGS}`)).toHaveLength(1))
  })

  it('is locked, with a plain reason, for someone who may not change it', async () => {
    mayChange = false
    serve()
    renderApp('/v/v1/settings')
    expect(await screen.findByLabelText(/automatiskt från fakturor/)).toBeDisabled()
    expect(screen.getByText('Bara en ägare kan ändra den här inställningen.')).toBeInTheDocument()
  })

  it('says it in words when the change is refused', async () => {
    serve({ [`PUT ${SETTINGS}`]: () => apiError(403, 'not_allowed') })
    renderApp('/v/v1/settings')
    fireEvent.click(await screen.findByLabelText(/automatiskt från fakturor/))
    expect(await screen.findByText('Du har inte behörighet att göra det här.')).toBeInTheDocument()
  })

  it('shows a friendly error with a retry, and "not found" for another venue', async () => {
    serve({ [`GET ${SETTINGS}`]: () => apiError(500, 'unknown') })
    renderApp('/v/v1/settings')
    expect(await screen.findByRole('button', { name: 'Försök igen' })).toBeInTheDocument()
    cleanup()
    serve({ [`GET ${SETTINGS}`]: () => apiError(404, 'not_found') })
    renderApp('/v/v1/settings')
    expect(await screen.findByText('Vi hittar inte det du letar efter.')).toBeInTheDocument()
  })

  it('is linked from the venue page, in English too', async () => {
    serve({ 'GET /api/venues/v1': () => json({ id: 'v1', name: 'Baren', role: 'owner' }) })
    await act(() => i18n.changeLanguage('en'))
    renderApp('/v/v1')
    expect(await screen.findByRole('link', { name: 'Settings' })).toHaveAttribute(
      'href',
      '/v/v1/settings',
    )
  })

  it('goes to the login screen when the session has ended (reading and changing)', async () => {
    serve({
      [`GET ${SETTINGS}`]: () => {
        ended = true
        return apiError(401, 'not_signed_in')
      },
    })
    renderApp('/v/v1/settings')
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
    cleanup()
    ended = false
    serve({
      [`PUT ${SETTINGS}`]: () => {
        ended = true
        return apiError(401, 'not_signed_in')
      },
    })
    renderApp('/v/v1/settings')
    fireEvent.click(await screen.findByLabelText(/automatiskt från fakturor/))
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
  })
})

// A line that is complete except that its ingredient is a name the venue does not have.
async function openAndFill(name: string) {
  renderApp('/v/v1/invoices/new')
  await screen.findByLabelText('Leverantör')
  type('Leverantör', 'Grossisten')
  typeIn(group('Rad 1').getByLabelText('Ingrediens'), name)
  fireEvent.blur(group('Rad 1').getByLabelText('Ingrediens'))
  typeIn(group('Rad 1').getByLabelText('Antal förpackningar'), '6')
  typeIn(group('Rad 1').getByLabelText('Storlek per förpackning'), '1')
  typeIn(group('Rad 1').getByLabelText(/Radens belopp/), '100')
  typeIn(group('Rad 1').getByLabelText('Enhet'), 'l')
}

describe('the review screen with the setting on', () => {
  it('does not block a name that matches nothing, says it will be created, and sends the name', async () => {
    autoAdd = true
    const requests = serve({
      [`POST ${BASE}/check`]: () =>
        json({
          ...CHECKED,
          will_create: [{ name: 'Sirap', unit_family: 'volume', lines: [1] }],
        }),
    })
    await openAndFill('Sirap')
    expect(screen.getByText('Skapas när du sparar: "Sirap"')).toBeInTheDocument()
    // the line already says it will be made: no "Skapa ... som ny ingrediens" block
    expect(screen.queryByRole('button', { name: /som ny ingrediens/ })).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Namn på den nya ingrediensen')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeEnabled()
    // what Save will make, as the API worked it out, is shown before Save
    expect(await screen.findByText('Sirap (Vätska), rad 1', {}, SLOW)).toBeInTheDocument()
    expect(screen.getByText('Det här skapas när du sparar')).toBeInTheDocument()
    const body = await sent(requests, `POST ${BASE}/check`).at(-1)!.json()
    expect(body.lines[0]).toMatchObject({ new_ingredient_name: 'Sirap', ingredient_id: null })
  })

  it('sends the name when saving, and the "ny" tag shows on the saved invoice', async () => {
    autoAdd = true
    const requests = serve({
      [`POST ${BASE}`]: () => json({ id: 'i9' }, 201),
      [`GET ${BASE}/i9`]: () => json(savedInvoice()),
    })
    await openAndFill('Sirap')
    fireEvent.click(screen.getByRole('button', { name: 'Spara faktura' }))
    expect(await screen.findByText('ny')).toBeInTheDocument()
    const body = await sent(requests, `POST ${BASE}`)[0].json()
    expect(body.lines[0]).toMatchObject({ new_ingredient_name: 'Sirap' })
    expect(screen.getByRole('link', { name: 'Sirap' })).toHaveAttribute(
      'href',
      '/v/v1/ingredients/new1',
    )
  })

  it('a name that matches an ingredient sends its id, not a new name', async () => {
    autoAdd = true
    const requests = serve()
    await openAndFill('läsk')
    await waitFor(() => expect(sent(requests, `POST ${BASE}/check`)).not.toHaveLength(0), SLOW)
    const body = await sent(requests, `POST ${BASE}/check`).at(-1)!.json()
    expect(body.lines[0]).toMatchObject({ ingredient_id: 'cola' })
    expect('new_ingredient_name' in body.lines[0]).toBe(false)
    expect(screen.queryByText(/Skapas när du sparar/)).not.toBeInTheDocument()
  })

  it('still blocks an ARCHIVED name, and offers nothing to create', async () => {
    autoAdd = true
    const requests = serve()
    await openAndFill('Gammal')
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeDisabled()
    expect(screen.getByText(/arkiverad ingrediens som heter "Gammal"/)).toBeInTheDocument()
    expect(screen.queryByText(/Skapas när du sparar/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /som ny ingrediens/ })).not.toBeInTheDocument()
    await act(async () => await new Promise((resolve) => setTimeout(resolve, 800)))
    expect(sent(requests, `POST ${BASE}/check`)).toHaveLength(0)
  })

  it('with the setting off a new name still blocks Save, as before', async () => {
    serve()
    await openAndFill('Sirap')
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeDisabled()
    expect(screen.queryByText(/Skapas när du sparar/)).not.toBeInTheDocument()
    expect(screen.getByText(/rad 1: välj en ingrediens/)).toBeInTheDocument()
    // with the setting off the quick-add button is there, as before
    expect(
      screen.getByRole('button', { name: 'Skapa "Sirap" som ny ingrediens' }),
    ).toBeInTheDocument()
  })

  it('says so on the screen when the invoice would make more than 30 new ingredients', async () => {
    autoAdd = true
    serve({
      [`POST ${BASE}/check`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              problems: [
                { line: null, field: 'new_ingredient_name', code: 'too_many_new_ingredients' },
              ],
            },
          },
          422,
        ),
    })
    await openAndFill('Sirap')
    expect(await screen.findByText(/fler än 30 nya ingredienser/, {}, SLOW)).toBeInTheDocument()
  })

  it('shows the API problem for a new name next to the ingredient box', async () => {
    autoAdd = true
    serve({
      [`POST ${BASE}`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              problems: [{ line: 1, field: 'new_ingredient_name', code: 'ingredient_archived' }],
            },
          },
          422,
        ),
    })
    await openAndFill('Sirap')
    fireEvent.click(screen.getByRole('button', { name: 'Spara faktura' }))
    expect(
      await screen.findByText('Den här ingrediensen är arkiverad. Återställ den först.'),
    ).toBeInTheDocument()
    expect(group('Rad 1').getByLabelText('Ingrediens')).toHaveAttribute('aria-invalid', 'true')
  })
})

function savedInvoice() {
  return {
    id: 'i9',
    supplier_name: 'Grossisten',
    invoice_number: null,
    invoice_date: '2026-06-10',
    total_ex_moms: '100',
    lines_sum: '100',
    difference: '0',
    mismatch: false,
    moms_total: null,
    moms_from_lines: null,
    moms_difference: null,
    rounding: null,
    total_to_pay: null,
    to_pay_difference: null,
    created_at: '2026-06-10T10:00:00Z',
    lines: [
      {
        id: 'l1',
        position: 1,
        kind: 'ingredient',
        text: 'Sirap',
        line_total: '100',
        packs: '6',
        pack_size: '1',
        pack_unit: 'l',
        moms_rate: null,
        attaches_to_line: null,
        ingredient: { id: 'new1', name: 'Sirap', archived: false, created_here: true },
        price: {
          id: 'p1',
          price_paid: '100',
          removed: false,
          shown: { unit: 'l', exact: '16.6666667', rounded: '16.67' },
        },
      },
    ],
  }
}

describe('where an ingredient made from an invoice is tagged', () => {
  it('the ingredient page links to the invoice that made it', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/units': () => json(UNITS),
      'GET /api/venues/v1/ingredients/id-Sirap': () =>
        json(detail('Sirap', [], { made_from_invoice_id: 'i9' })),
      'GET /api/venues/v1/ingredients': () => json([ingredient('Sirap')]),
    })
    renderApp('/v/v1/ingredients/id-Sirap')
    expect(await screen.findByRole('link', { name: 'Skapades från en faktura' })).toHaveAttribute(
      'href',
      '/v/v1/invoices/i9',
    )
  })

  it('an ingredient typed by hand has no such link', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/units': () => json(UNITS),
      'GET /api/venues/v1/ingredients/id-Vodka': () => json(detail('Vodka', [])),
      'GET /api/venues/v1/ingredients': () => json([ingredient('Vodka')]),
    })
    renderApp('/v/v1/ingredients/id-Vodka')
    await screen.findByText('Vodka')
    expect(screen.queryByRole('link', { name: 'Skapades från en faktura' })).not.toBeInTheDocument()
  })
})
