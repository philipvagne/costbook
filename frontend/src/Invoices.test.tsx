import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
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
  ended = false
  localStorage.clear()
  sessionStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const BASE = '/api/venues/v1/invoices'
// Once any call answers 401 the session is over, so "me" says so too (as the real API would).
let ended = false
const NOT_SIGNED_IN = () => {
  ended = true
  return apiError(401, 'not_signed_in')
}
const LIST = [
  ingredient('Läsk', { id: 'cola', unit_family: 'volume' }),
  ingredient('Mjöl', { id: 'flour', unit_family: 'weight' }),
]

function summary(extra: Record<string, unknown> = {}) {
  return {
    id: 'i1',
    supplier_name: 'Dryckesgrossisten AB',
    invoice_number: '2026-0042',
    invoice_date: '2026-06-10',
    total_ex_moms: '1056',
    line_count: 2,
    mismatch: false,
    created_at: '2026-06-10T10:00:00Z',
    ...extra,
  }
}

function line(position: number, extra: Record<string, unknown> = {}) {
  return {
    id: `l${position}`,
    position,
    kind: 'ingredient',
    text: 'Läsk 24x33cl',
    line_total: '1056',
    packs: '96',
    pack_size: '33',
    pack_unit: 'cl',
    moms_rate: null,
    attaches_to_line: null,
    ingredient: { id: 'cola', name: 'Läsk', archived: false },
    price: {
      id: 'p1',
      price_paid: '1056',
      removed: false,
      shown: { unit: 'l', exact: '33.3333333', rounded: '33.33' },
    },
    ...extra,
  }
}

function invoiceOut(extra: Record<string, unknown> = {}) {
  return {
    ...summary(),
    lines: [
      line(1),
      line(2, { kind: 'pant', text: 'Pant', line_total: '96', ingredient: null, price: null }),
    ],
    lines_sum: '1152',
    difference: '96',
    mismatch: false,
    moms_total: null,
    moms_from_lines: null,
    moms_difference: null,
    rounding: null,
    total_to_pay: null,
    to_pay_difference: null,
    ...extra,
  }
}

const CHECKED = {
  total_ex_moms: '1056',
  total_given: true,
  lines_sum: '1056',
  difference: '0',
  mismatch: false,
  to_pay_difference: null,
  moms_from_lines: null,
  moms_difference: null,
  lines: [
    {
      line: 1,
      price_paid: '1056',
      shown: { unit: 'l', exact: '33.3333333', rounded: '33.33' },
      current: null,
    },
  ],
  warnings: [],
  will_create: [],
}

function serve(extra: Record<string, (r: Request) => Response | Promise<Response>> = {}) {
  return fakeApi({
    'GET /api/auth/me': () => (ended ? apiError(401, 'not_signed_in') : json(ME_WITH_VENUE)),
    'GET /api/units': () => json(UNITS),
    'GET /api/venues/v1/settings': () => json({ auto_add_ingredients: false, can_change: true }),
    'GET /api/venues/v1/ingredients': () => json(LIST),
    [`GET ${BASE}`]: () =>
      json([summary(), summary({ id: 'i2', mismatch: true, invoice_number: null })]),
    [`GET ${BASE}/i1`]: () => json(invoiceOut()),
    ...extra,
  })
}

const sent = (requests: Request[], key: string) =>
  requests.filter((r) => `${r.method} ${new URL(r.url).pathname}` === key)

function type(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

// Longer than the pause before the automatic check (500 ms).
const SLOW = { timeout: 4000 }

async function fillOneLine() {
  await screen.findByLabelText('Leverantör')
  type('Leverantör', 'Dryckesgrossisten AB')
  type('Totalt utan moms (kr)', '1056')
  type('Ingrediens', 'Läsk')
  type('Antal förpackningar', '96')
  type('Storlek per förpackning', '33')
  type(/Radens belopp/, '1056')
}

const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

describe('the invoice list', () => {
  it('shows saved invoices, with a tag on the one whose totals did not add up', async () => {
    serve()
    renderApp('/v/v1/invoices')
    expect(await screen.findByText(/Dryckesgrossisten AB · 2026-0042/)).toBeInTheDocument()
    expect(screen.getAllByText('Summorna stämmer inte')).toHaveLength(1)
    expect(screen.getAllByText('2 rader')).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'Ny faktura' })).toHaveAttribute(
      'href',
      '/v/v1/invoices/new',
    )
  })

  it('says what to do when there are none', async () => {
    serve({ [`GET ${BASE}`]: () => json([]) })
    renderApp('/v/v1/invoices')
    expect(await screen.findByText(/Du har inga fakturor än/)).toBeInTheDocument()
  })

  it('shows a friendly message and a retry when loading fails', async () => {
    serve({ [`GET ${BASE}`]: () => apiError(500, 'boom') })
    renderApp('/v/v1/invoices')
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Försök igen' })).toBeInTheDocument()
  })

  it('shows "not found" for someone else’s venue', async () => {
    serve({ [`GET ${BASE}`]: () => apiError(404, 'not_found') })
    renderApp('/v/v1/invoices')
    expect(await screen.findByText('Vi hittar inte det du letar efter.')).toBeInTheDocument()
  })
})

const group = (name: string) => within(screen.getByRole('group', { name }))

describe('the review screen, typed by hand', () => {
  it('lets the unit list follow the chosen ingredient, and keeps a unit that still fits', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    // nothing chosen yet: every unit is on offer, grouped by kind
    expect(within(screen.getByLabelText('Enhet')).getAllByRole('group')).toHaveLength(3)
    type('Ingrediens', 'Läsk')
    const units = () =>
      within(screen.getByLabelText('Enhet'))
        .getAllByRole('option')
        .map((o) => o.textContent)
    expect(units()).toEqual(['ml', 'cl', 'dl', 'l'])
    type('Enhet', 'dl')
    type('Ingrediens', 'mjöl') // any case works
    expect(units()).toEqual(['g', 'kg'])
    expect(screen.getByLabelText('Enhet')).toHaveValue('kg') // dl does not fit weight
    type('Ingrediens', 'Läsk')
    expect(screen.getByLabelText('Enhet')).toHaveValue('cl') // the default again
  })

  it('has four boxes per ingredient line, the rest behind "more", and a list of names', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    const row = group('Rad 1')
    for (const label of ['Ingrediens', 'Antal förpackningar', 'Storlek per förpackning', 'Enhet']) {
      expect(row.getByLabelText(label)).toBeInTheDocument()
    }
    const more = screen.getByText('Fler uppgifter (text, moms, pant)').closest('details')
    expect(more).not.toHaveAttribute('open')
    const options = document.querySelectorAll('#ingredient-names option')
    expect(Array.from(options).map((o) => o.getAttribute('value'))).toEqual(['Läsk', 'Mjöl'])
    expect(screen.getByLabelText('Ingrediens')).toHaveAttribute('list', 'ingredient-names')
  })

  it('checks by itself after a pause, sends the draft as text and shows what the API worked out', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    expect(sent(requests, `POST ${BASE}/check`)).toHaveLength(0) // not at once
    expect(await screen.findByText('Raderna stämmer med totalen.', {}, SLOW)).toBeInTheDocument()
    expect(screen.getByText('33,33 kr per l')).toBeInTheDocument()
    expect(screen.getByText('Betalt: 1056 kr')).toBeInTheDocument()
    expect(sent(requests, `POST ${BASE}/check`)).toHaveLength(1) // one check for the whole typing
    const [request] = sent(requests, `POST ${BASE}/check`)
    expect(request.headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(await request.json()).toMatchObject({
      supplier_name: 'Dryckesgrossisten AB',
      total_ex_moms: '1056',
      lines: [
        {
          kind: 'ingredient',
          ingredient_id: 'cola',
          text: 'Läsk', // no text typed: the ingredient's name
          packs: '96',
          pack_size: '33',
          pack_unit: 'cl',
          line_total: '1056',
        },
      ],
    })
    expect(sent(requests, `POST ${BASE}`)).toHaveLength(0) // a check saves nothing
  })

  it('does not check a draft that is still being filled in', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    type('Leverantör', 'Grossisten')
    type('Ingrediens', 'Läsk')
    type('Antal förpackningar', '96') // size and amount are still missing
    expect(screen.getByText(/Kontrollen körs av sig själv/)).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 800))
    expect(sent(requests, `POST ${BASE}/check`)).toHaveLength(0)
  })

  it('leaves the total out when it is blank and says it was not compared', async () => {
    const requests = serve({
      [`POST ${BASE}/check`]: () => json({ ...CHECKED, total_given: false }),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    type('Totalt utan moms (kr)', '')
    expect(
      await screen.findByText('Totalen har inte jämförts med fakturan.', {}, SLOW),
    ).toBeInTheDocument()
    const body = await sent(requests, `POST ${BASE}/check`).at(-1)!.json()
    expect('total_ex_moms' in body).toBe(false)
  })

  it('never lets an old answer replace a newer one', async () => {
    const release: Array<() => void> = []
    let calls = 0
    serve({
      [`POST ${BASE}/check`]: async () => {
        const mine = ++calls
        await new Promise<void>((resolve) => release.push(resolve))
        return json({ ...CHECKED, lines_sum: mine === 1 ? '111' : '222' })
      },
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    await waitFor(() => expect(release).toHaveLength(1), SLOW) // the first check is on its way
    type('Storlek per förpackning', '50') // the draft changes while it travels
    await waitFor(() => expect(release).toHaveLength(2), SLOW)
    release[1]() // the NEWER answer arrives first ...
    expect(await screen.findByText('222 kr')).toBeInTheDocument()
    release[0]() // ... and the old one afterwards
    await act(async () => {})
    expect(screen.getByText('222 kr')).toBeInTheDocument()
    expect(screen.queryByText('111 kr')).not.toBeInTheDocument()
  })

  it('throws away an old answer as soon as anything is edited', async () => {
    serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    await screen.findByText('Raderna stämmer med totalen.', {}, SLOW)
    type('Totalt utan moms (kr)', '1')
    await waitFor(() =>
      expect(screen.queryByText('Raderna stämmer med totalen.')).not.toBeInTheDocument(),
    )
  })

  it('shows no red message for a box until the person has left it', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    type('Ingrediens', 'Lä') // matches no ingredient
    type('Antal förpackningar', '')
    expect(screen.queryByText('Välj en ingrediens')).not.toBeInTheDocument()
    fireEvent.blur(screen.getByLabelText('Ingrediens'))
    expect(screen.getByText('Välj en ingrediens')).toBeInTheDocument()
    expect(screen.getByLabelText('Ingrediens')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.queryByText('Fyll i den här rutan.')).not.toBeInTheDocument() // packs not left
  })

  it('keeps Save off, says why in plain words, and shows where', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeDisabled()
    expect(screen.getByText(/Du kan inte spara än: skriv leverantörens namn/)).toBeInTheDocument()
    type('Leverantör', 'Grossisten')
    type('Ingrediens', 'Okänd')
    expect(screen.getByText(/rad 1: välj en ingrediens/)).toBeInTheDocument()
    click('Visa var')
    expect(screen.getByLabelText('Ingrediens')).toHaveFocus()
    expect(screen.getByText('Välj en ingrediens')).toBeInTheDocument() // now shown
  })

  it('asks for a tick before saving a mismatch, and sends it', async () => {
    const requests = serve({
      [`POST ${BASE}/check`]: () => json({ ...CHECKED, difference: '-16', mismatch: true }),
      [`POST ${BASE}`]: () => json(invoiceOut(), 201),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    expect(
      await screen.findByText(/Summorna stämmer inte\. Kolla raderna/, {}, SLOW),
    ).toBeInTheDocument()
    expect(screen.getByText('-16 kr')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeDisabled()
    fireEvent.click(screen.getByLabelText(/Spara fakturan ändå/))
    click('Spara faktura')
    expect(await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })).toBeInTheDocument()
    expect(await sent(requests, `POST ${BASE}`)[0].json()).toMatchObject({
      acknowledge_mismatch: true,
    })
  })

  it('puts each problem from a refused save next to its own box and moves the cursor to the first', async () => {
    serve({
      [`POST ${BASE}`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              problems: [
                { line: null, field: 'supplier_name', code: 'invalid_supplier' },
                { line: 1, field: 'packs', code: 'invalid_packs' },
              ],
            },
          },
          422,
        ),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Spara faktura')
    const supplier = await screen.findByLabelText('Leverantör')
    await waitFor(() => expect(supplier).toHaveFocus())
    expect(supplier).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Skriv leverantörens namn, högst 100 tecken.')).toBeInTheDocument()
    expect(screen.getByLabelText('Antal förpackningar')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByLabelText('Totalt utan moms (kr)')).not.toHaveAttribute('aria-invalid')
  })

  it('shows a problem the check found only for a box that was left', async () => {
    serve({
      [`POST ${BASE}/check`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              problems: [{ line: 1, field: 'packs', code: 'invalid_packs' }],
            },
          },
          422,
        ),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    await act(async () => await new Promise((resolve) => setTimeout(resolve, 900)))
    expect(screen.getByLabelText('Antal förpackningar')).not.toHaveAttribute('aria-invalid')
    fireEvent.blur(screen.getByLabelText('Antal förpackningar'))
    expect(screen.getByLabelText('Antal förpackningar')).toHaveAttribute('aria-invalid', 'true')
  })

  it('warns about an invoice that is already saved', async () => {
    serve({
      [`POST ${BASE}/check`]: () =>
        json({ ...CHECKED, warnings: [{ code: 'duplicate_invoice', line: null }] }),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    expect(await screen.findByText(/redan sparat en faktura/, {}, SLOW)).toBeInTheDocument()
  })

  it('saves once even when the button is pressed twice, and keeps nothing in browser storage', async () => {
    let release: () => void = () => {}
    const slow = new Promise<void>((resolve) => (release = resolve))
    const requests = serve({
      [`POST ${BASE}`]: async () => {
        await slow // the answer is held back, so both presses happen while it is on its way
        return json(invoiceOut(), 201)
      },
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    const save = screen.getByRole('button', { name: 'Spara faktura' })
    fireEvent.click(save)
    fireEvent.click(save)
    release()
    await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })
    expect(sent(requests, `POST ${BASE}`)).toHaveLength(1)
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
  })

  it('never saves on Enter in a text box; only the Save button saves', async () => {
    const requests = serve({
      [`POST ${BASE}/check`]: () => json(CHECKED),
      [`POST ${BASE}`]: () => json(invoiceOut(), 201),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine() // a complete, valid invoice: Save is possible
    type('Pant för raden (kr)', '96')
    click('Lägg till övrig rad')
    const other = group('Övrig rad 1')
    fireEvent.change(other.getByLabelText('Text på raden'), { target: { value: 'Frakt' } })
    fireEvent.change(other.getByLabelText(/Radens belopp/), { target: { value: '50' } })
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeEnabled()
    const boxes = [
      screen.getByLabelText('Leverantör'),
      group('Rad 1').getByLabelText(/Radens belopp/),
      screen.getByLabelText('Pant för raden (kr)'),
      other.getByLabelText('Text på raden'),
    ]
    for (const box of boxes) {
      fireEvent.keyDown(box, { key: 'Enter' })
      fireEvent.keyPress(box, { key: 'Enter', charCode: 13 })
      // what a browser does for Enter in a text box of a form: it submits the form
      fireEvent.submit(box.closest('form')!)
    }
    await act(async () => {})
    expect(sent(requests, `POST ${BASE}`)).toHaveLength(0)
    click('Spara faktura') // the button still saves
    await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })
    expect(sent(requests, `POST ${BASE}`)).toHaveLength(1)
  })

  it('shows a refused save as a sentence, and a duplicate as its own message', async () => {
    serve({ [`POST ${BASE}`]: () => apiError(409, 'duplicate_invoice') })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Spara faktura')
    expect(
      await screen.findByText('Du har redan sparat en faktura med samma leverantör och nummer.'),
    ).toBeInTheDocument()
  })

  it('shows the tick box when a save is refused for a mismatch, even before a check answered', async () => {
    serve({ [`POST ${BASE}`]: () => apiError(422, 'total_mismatch_not_acknowledged') })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Spara faktura')
    expect(await screen.findByLabelText(/Spara fakturan ändå/)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(/Kryssa i rutan/) // the error, and the reason line
  })

  it('sends a pant amount typed on an ingredient line as a pant line attached to it', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    type('Pant för raden (kr)', '96')
    await screen.findByText('Raderna stämmer med totalen.', {}, SLOW)
    const body = await sent(requests, `POST ${BASE}/check`).at(-1)!.json()
    expect(body.lines).toHaveLength(2) // the typed line, then the attached pant
    expect(body.lines[0]).toMatchObject({ kind: 'ingredient', line_total: '1056' })
    expect(body.lines[1]).toMatchObject({
      kind: 'pant',
      line_total: '96',
      attaches_to_line: 1,
      text: 'Pant Läsk',
    })
  })

  it('shows a problem on the attached pant line at the pant box of its own row, opened', async () => {
    serve({
      [`POST ${BASE}`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              // line 2 is the pant line made from the pant box of the one typed line
              problems: [{ line: 2, field: 'line_total', code: 'invalid_price' }],
            },
          },
          422,
        ),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    type('Pant för raden (kr)', 'abc')
    click('Spara faktura')
    const box = await screen.findByLabelText('Pant för raden (kr)')
    await waitFor(() => expect(box).toHaveFocus())
    expect(box).toHaveAttribute('aria-invalid', 'true')
    expect(box.closest('details')).toHaveAttribute('open') // the message is not hidden
    expect(screen.getByText('Priset stämmer inte. Skriv till exempel 312,50.')).toBeInTheDocument()
  })

  it('keeps a discount pointing at the same item when an earlier item is removed', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Lägg till rad')
    const second = group('Rad 2')
    fireEvent.change(second.getByLabelText('Ingrediens'), { target: { value: 'Mjöl' } })
    fireEvent.change(second.getByLabelText('Antal förpackningar'), { target: { value: '2' } })
    fireEvent.change(second.getByLabelText('Storlek per förpackning'), { target: { value: '5' } })
    fireEvent.change(second.getByLabelText(/Radens belopp/), { target: { value: '100' } })
    click('Lägg till övrig rad')
    const other = group('Övrig rad 1')
    fireEvent.change(other.getByLabelText('Typ av rad'), { target: { value: 'discount' } })
    fireEvent.change(other.getByLabelText('Text på raden'), { target: { value: 'Rabatt' } })
    fireEvent.change(other.getByLabelText(/Radens belopp/), { target: { value: '-10' } })
    fireEvent.change(other.getByLabelText('Gäller'), { target: { value: '2' } }) // item key 2
    fireEvent.click(screen.getByRole('button', { name: 'Ta bort rad 1' }))
    // it still means the flour line, which is now line 1
    expect(group('Övrig rad 1').getByLabelText('Gäller')).toHaveValue('2')
    await screen.findByText('Raderna stämmer med totalen.', {}, SLOW)
    const body = await sent(requests, `POST ${BASE}/check`).at(-1)!.json()
    expect(body.lines[1]).toMatchObject({ kind: 'discount', attaches_to_line: 1 })
  })

  it('clears a discount when the item it pointed at is removed', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    type('Ingrediens', 'Läsk')
    click('Lägg till övrig rad')
    const other = group('Övrig rad 1')
    fireEvent.change(other.getByLabelText('Typ av rad'), { target: { value: 'pant' } })
    fireEvent.change(other.getByLabelText('Gäller'), { target: { value: '1' } })
    expect(other.getByLabelText('Gäller')).toHaveValue('1')
    click('Ta bort rad 1')
    expect(group('Övrig rad 1').getByLabelText('Gäller')).toHaveValue('')
  })
})

describe('one saved invoice', () => {
  it('shows lines, what each made, and links to the ingredient', async () => {
    serve()
    renderApp('/v/v1/invoices/i1')
    expect(await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })).toBeInTheDocument()
    expect(screen.getByText('Gav priset 33,33 kr per l')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Läsk' })).toHaveAttribute(
      'href',
      '/v/v1/ingredients/cola',
    )
    expect(screen.getByText('1152 kr')).toBeInTheDocument()
  })

  it('shows a pant line under the product it belongs to, not as a separate line', async () => {
    const pant = line(2, {
      id: 'l2',
      kind: 'pant',
      text: 'Pant 24x33cl',
      line_total: '96',
      packs: null,
      pack_size: null,
      pack_unit: null,
      ingredient: null,
      price: null,
      attaches_to_line: 1,
    })
    serve({ [`GET ${BASE}/i1`]: () => json(invoiceOut({ lines: [line(1), pant] })) })
    renderApp('/v/v1/invoices/i1')
    await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })
    const product = screen.getByText('Läsk 24x33cl').closest('li') as HTMLElement
    expect(within(product).getByText('Pant 24x33cl')).toBeInTheDocument()
    expect(within(product).getByText('96 kr')).toBeInTheDocument()
    expect(screen.getAllByText('Pant 24x33cl')).toHaveLength(1) // not listed a second time
    expect(screen.queryByText('Rad 2')).not.toBeInTheDocument()
  })

  it('asks in two steps, says the prices go away too, and goes back to the list', async () => {
    let deleted = false
    const requests = serve({
      [`DELETE ${BASE}/i1`]: () => {
        deleted = true
        return new Response(null, { status: 204 })
      },
      // like the real API: a deleted invoice is gone (404)
      [`GET ${BASE}/i1`]: () => (deleted ? apiError(404, 'not_found') : json(invoiceOut())),
      [`GET ${BASE}`]: () => json([]),
    })
    renderApp('/v/v1/invoices/i1')
    await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })
    click('Ta bort fakturan')
    expect(
      screen.getByText(/Det 1 pris den gav på ingredienserna försvinner också/),
    ).toBeInTheDocument()
    expect(sent(requests, `DELETE ${BASE}/i1`)).toHaveLength(0)
    click('Avbryt')
    expect(sent(requests, `DELETE ${BASE}/i1`)).toHaveLength(0)
    click('Ta bort fakturan')
    click('Ja, ta bort')
    await waitFor(() => expect(screen.getByTestId('address')).toHaveTextContent('/v/v1/invoices'))
    expect(sent(requests, `DELETE ${BASE}/i1`)).toHaveLength(1)
    // the page never asked for the deleted invoice again (that would flash "not found")
    expect(sent(requests, `GET ${BASE}/i1`)).toHaveLength(1)
    expect(screen.queryByText('Vi hittar inte det du letar efter.')).not.toBeInTheDocument()
  })

  it('is "not found" for another venue’s invoice', async () => {
    serve({ [`GET ${BASE}/i1`]: () => apiError(404, 'not_found') })
    renderApp('/v/v1/invoices/i1')
    expect(await screen.findByText('Vi hittar inte det du letar efter.')).toBeInTheDocument()
  })
})

describe('where a price came from', () => {
  it('marks a price from an invoice in the price history', async () => {
    serve({
      'GET /api/venues/v1/ingredients/cola': () =>
        json(
          detail('Läsk', [
            { ...priceRow('p1', '2026-06-10'), source: 'invoice' },
            priceRow('p0', '2026-06-01'),
          ]),
        ),
    })
    renderApp('/v/v1/ingredients/cola')
    expect(await screen.findByText('Från faktura')).toBeInTheDocument()
    expect(screen.getAllByText('Från faktura')).toHaveLength(1)
  })
})

describe('a session that ended on every invoice call', () => {
  async function expectLogin() {
    expect(await screen.findByLabelText('E-postadress', {}, SLOW)).toBeInTheDocument()
  }

  it('the list', async () => {
    serve({ [`GET ${BASE}`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices')
    await expectLogin()
  })

  it('one invoice', async () => {
    serve({ [`GET ${BASE}/i1`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices/i1')
    await expectLogin()
  })

  it('check', async () => {
    serve({ [`POST ${BASE}/check`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    await expectLogin()
  })

  it('save', async () => {
    serve({ [`POST ${BASE}`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Spara faktura')
    await expectLogin()
  })

  it('delete', async () => {
    serve({ [`DELETE ${BASE}/i1`]: NOT_SIGNED_IN })
    renderApp('/v/v1/invoices/i1')
    await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })
    click('Ta bort fakturan')
    click('Ja, ta bort')
    await expectLogin()
  })
})
