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
}

function serve(extra: Record<string, (r: Request) => Response | Promise<Response>> = {}) {
  return fakeApi({
    'GET /api/auth/me': () => (ended ? apiError(401, 'not_signed_in') : json(ME_WITH_VENUE)),
    'GET /api/units': () => json(UNITS),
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

async function fillOneLine() {
  await screen.findByLabelText('Leverantör')
  type('Leverantör', 'Dryckesgrossisten AB')
  type('Totalt utan moms (kr)', '1056')
  type('Text på raden', 'Läsk 24x33cl')
  type('Ingrediens', 'cola')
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

describe('typing in an invoice', () => {
  it('lets the unit list follow the chosen ingredient and hides amounts on other kinds', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    type('Ingrediens', 'cola')
    const unit = screen.getByLabelText('Enhet')
    expect(
      within(unit)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['ml', 'cl', 'dl', 'l'])
    type('Ingrediens', 'flour')
    expect(
      within(screen.getByLabelText('Enhet'))
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['g', 'kg'])
    expect(screen.getByLabelText('Enhet')).toHaveValue('kg') // the old cl does not fit weight
    type('Typ av rad', 'pant')
    expect(screen.queryByLabelText('Antal förpackningar')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Ingrediens')).not.toBeInTheDocument()
  })

  it('check sends the draft as text and shows only what the API worked out', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Kontrollera')
    expect(await screen.findByText('Raderna stämmer med totalen.')).toBeInTheDocument()
    expect(screen.getByText('33,33 kr per l')).toBeInTheDocument()
    expect(screen.getByText('Betalt: 1056 kr')).toBeInTheDocument()
    const [request] = sent(requests, `POST ${BASE}/check`)
    expect(request.headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(await request.json()).toMatchObject({
      supplier_name: 'Dryckesgrossisten AB',
      total_ex_moms: '1056',
      lines: [
        {
          kind: 'ingredient',
          ingredient_id: 'cola',
          packs: '96',
          pack_size: '33',
          pack_unit: 'cl',
          line_total: '1056',
        },
      ],
    })
    expect(sent(requests, `POST ${BASE}`)).toHaveLength(0) // check saves nothing
  })

  it('shows the difference and asks for a tick before saving a mismatch', async () => {
    const requests = serve({
      [`POST ${BASE}/check`]: () => json({ ...CHECKED, difference: '-16', mismatch: true }),
      [`POST ${BASE}`]: () => json(invoiceOut(), 201),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Kontrollera')
    expect(await screen.findByText(/Summorna stämmer inte\. Kolla raderna/)).toBeInTheDocument()
    expect(screen.getByText('-16 kr')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/Spara fakturan ändå/))
    click('Spara faktura')
    expect(await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })).toBeInTheDocument()
    expect(await sent(requests, `POST ${BASE}`)[0].json()).toMatchObject({
      acknowledge_mismatch: true,
    })
  })

  it('puts each problem next to its own box and moves the cursor to the first', async () => {
    serve({
      [`POST ${BASE}/check`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              problems: [
                { line: null, field: 'supplier_name', code: 'invalid_supplier' },
                { line: 1, field: 'packs', code: 'invalid_packs' },
                { line: 1, field: 'ingredient_id', code: 'ingredient_required' },
              ],
            },
          },
          422,
        ),
    })
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    click('Kontrollera')
    const supplier = await screen.findByLabelText('Leverantör')
    await waitFor(() => expect(supplier).toHaveFocus())
    expect(supplier).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Skriv leverantörens namn, högst 100 tecken.')).toBeInTheDocument()
    expect(screen.getByLabelText('Antal förpackningar')).toHaveAttribute('aria-invalid', 'true')
    expect(
      screen.getByText('Antal förpackningar ska vara ett helt tal, 1–10 000.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Välj vilken ingrediens raden gäller.')).toBeInTheDocument()
    expect(screen.getByLabelText('Totalt utan moms (kr)')).not.toHaveAttribute('aria-invalid')
  })

  it('warns about an invoice that is already saved, but still lets it be checked', async () => {
    serve({
      [`POST ${BASE}/check`]: () =>
        json({ ...CHECKED, warnings: [{ code: 'duplicate_invoice', line: null }] }),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Kontrollera')
    expect(await screen.findByText(/redan sparat en faktura/)).toBeInTheDocument()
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
    // (The button is also disabled at once, so this shows the outcome, not which guard did it.)
    const save = screen.getByRole('button', { name: 'Spara faktura' })
    fireEvent.click(save)
    fireEvent.click(save)
    release()
    await screen.findByRole('heading', { name: /Dryckesgrossisten AB/ })
    expect(sent(requests, `POST ${BASE}`)).toHaveLength(1)
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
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

  it('shows the tick box when a save is refused for a mismatch, even without a check first', async () => {
    serve({ [`POST ${BASE}`]: () => apiError(422, 'total_mismatch_not_acknowledged') })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Spara faktura')
    expect(await screen.findByLabelText(/Spara fakturan ändå/)).toBeInTheDocument()
    expect(screen.getByText(/Kryssa i rutan/)).toBeInTheDocument()
  })

  it('throws away an old check and old errors as soon as anything is edited', async () => {
    serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Kontrollera')
    await screen.findByText('Raderna stämmer med totalen.')
    await waitFor(() => expect(screen.getByLabelText('Leverantör')).toBeEnabled()) // request finished
    type('Totalt utan moms (kr)', '1')
    await waitFor(() =>
      expect(screen.queryByText('Raderna stämmer med totalen.')).not.toBeInTheDocument(),
    )
  })

  it('keeps the unit when the ingredient is changed to one of the same kind and back', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    type('Ingrediens', 'cola')
    type('Enhet', 'dl')
    type('Ingrediens', 'flour')
    expect(screen.getByLabelText('Enhet')).toHaveValue('kg')
    type('Ingrediens', 'cola')
    expect(screen.getByLabelText('Enhet')).toHaveValue('cl') // weight unit does not fit: default
  })

  it('clears a discount when the line it pointed at stops being an ingredient line', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    click('Lägg till rad')
    fireEvent.change(screen.getAllByLabelText('Typ av rad')[1], { target: { value: 'discount' } })
    fireEvent.change(screen.getByLabelText('Rabatten gäller'), { target: { value: '1' } })
    expect(screen.getByLabelText('Rabatten gäller')).toHaveValue('1')
    fireEvent.change(screen.getAllByLabelText('Typ av rad')[0], { target: { value: 'pant' } })
    expect(screen.getByLabelText('Rabatten gäller')).toHaveValue('')
  })

  it('sends a pant amount typed on an ingredient line as a pant line attached to it', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    type('Pant för raden (kr)', '96')
    click('Kontrollera')
    await screen.findByText('Raderna stämmer med totalen.')
    const body = await sent(requests, `POST ${BASE}/check`)[0].json()
    expect(body.lines).toHaveLength(2) // the typed line, then the attached pant
    expect(body.lines[0]).toMatchObject({ kind: 'ingredient', line_total: '1056' })
    expect(body.lines[1]).toMatchObject({
      kind: 'pant',
      line_total: '96',
      attaches_to_line: 1,
      text: 'Pant Läsk 24x33cl',
    })
  })

  it('maps a problem on the second extra pant line to the right line, skipping lines without pant', async () => {
    serve({
      [`POST ${BASE}/check`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              // 3 typed lines; extra pant lines are 4 (for line 1) and 5 (for line 3)
              problems: [{ line: 5, field: 'line_total', code: 'invalid_price' }],
            },
          },
          422,
        ),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Lägg till rad')
    click('Lägg till rad')
    const pantBoxes = () => screen.getAllByLabelText('Pant för raden (kr)')
    fireEvent.change(pantBoxes()[0], { target: { value: '96' } })
    fireEvent.change(pantBoxes()[2], { target: { value: 'abc' } })
    click('Kontrollera')
    await waitFor(() => expect(pantBoxes()[2]).toHaveAttribute('aria-invalid', 'true'))
    expect(pantBoxes()[0]).not.toHaveAttribute('aria-invalid')
    expect(pantBoxes()[1]).not.toHaveAttribute('aria-invalid')
  })

  it('sends no pant line when the pant box is empty, and only ingredient lines have the box', async () => {
    const requests = serve({ [`POST ${BASE}/check`]: () => json(CHECKED) })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    click('Kontrollera')
    await screen.findByText('Raderna stämmer med totalen.')
    expect((await sent(requests, `POST ${BASE}/check`)[0].json()).lines).toHaveLength(1)
    type('Typ av rad', 'pant')
    expect(screen.queryByLabelText('Pant för raden (kr)')).not.toBeInTheDocument()
  })

  it('shows a problem on the attached pant line at the pant box of its own line', async () => {
    serve({
      [`POST ${BASE}/check`]: () =>
        json(
          {
            detail: {
              code: 'invalid_invoice',
              // line 2 is the pant line the form added after its one typed line
              problems: [{ line: 2, field: 'line_total', code: 'invalid_price' }],
            },
          },
          422,
        ),
    })
    renderApp('/v/v1/invoices/new')
    await fillOneLine()
    type('Pant för raden (kr)', 'abc')
    click('Kontrollera')
    const box = await screen.findByLabelText('Pant för raden (kr)')
    await waitFor(() => expect(box).toHaveFocus())
    expect(box).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Priset stämmer inte. Skriv till exempel 312,50.')).toBeInTheDocument()
  })

  it('removing a line keeps the numbers right for a discount that points at a later line', async () => {
    serve()
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    click('Lägg till rad')
    click('Lägg till rad')
    const kinds = screen.getAllByLabelText('Typ av rad')
    fireEvent.change(kinds[2], { target: { value: 'discount' } })
    fireEvent.change(screen.getByLabelText('Rabatten gäller'), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ta bort rad 1' }))
    // the discount is now line 2 and its old target (line 2) is line 1
    expect(screen.getByLabelText('Rabatten gäller')).toHaveValue('1')
  })

  it('can add a new ingredient beside the invoice, and it appears in the picker', async () => {
    let created = false
    serve({
      'GET /api/venues/v1/ingredients': () => json(created ? [...LIST, ingredient('Sirap')] : LIST),
      'POST /api/venues/v1/ingredients': () => {
        created = true
        return json(ingredient('Sirap'), 201)
      },
    })
    renderApp('/v/v1/invoices/new')
    await screen.findByLabelText('Leverantör')
    click('Ny ingrediens')
    fireEvent.change(await screen.findByLabelText('Namn'), { target: { value: 'Sirap' } })
    click('Spara')
    await waitFor(() =>
      expect(
        within(screen.getByLabelText('Ingrediens')).getByRole('option', { name: 'Sirap' }),
      ).toBeInTheDocument(),
    )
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
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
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
    click('Kontrollera')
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
