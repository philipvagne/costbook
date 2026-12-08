import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import { NOTICE_KEY } from './pages/UploadInvoicePage'
import { apiError, fakeApi, ingredient, json, ME_WITH_VENUE, UNITS } from './test/fakeApi'
import { renderApp } from './test/renderApp'

// Reading in an invoice: the upload page, the draft it opens, and what it never does.

const BASE = '/api/venues/v1/invoices'
const UPLOAD = '/api/venues/v1/imports/invoices'
const SLOW = { timeout: 4000 } // longer than the 500 ms pause before the automatic check
let ended = false
let autoAdd = false

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken('csrf-123')
  ended = false
  autoAdd = false
  window.localStorage.clear()
  window.sessionStorage.clear()
  URL.createObjectURL = vi.fn(() => 'blob:the-file')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const NOT_SIGNED_IN = () => {
  ended = true
  return apiError(401, 'not_signed_in')
}

function draftLine(extra: Record<string, unknown> = {}) {
  return {
    kind: 'ingredient',
    kind_source: 'default',
    text: 'Läsk 24x33cl BRK',
    line_total: '1056.00',
    packs: '96',
    pack_size: '33',
    pack_unit: 'cl',
    moms_rate: '25',
    ingredient: { id: 'cola', name: 'Läsk', archived: false },
    match: 'name',
    suggested_name: null,
    attaches_to_line: null,
    warnings: [],
    ...extra,
  }
}

const PANT_LINE = draftLine({
  kind: 'pant',
  kind_source: 'words',
  text: 'Pant 24x33cl BRK',
  line_total: '96.00',
  packs: null,
  pack_size: null,
  pack_unit: null,
  moms_rate: null,
  ingredient: null,
  match: 'none',
  attaches_to_line: 1,
})

const MILK_LINE = draftLine({
  text: 'Mjölk 1,5% 12x1L',
  line_total: '468.00',
  packs: '36',
  pack_size: '1',
  pack_unit: 'l',
  ingredient: null,
  match: 'none',
  suggested_name: 'Mjölk 1,5%',
})

function answer(lines: unknown[] = [draftLine(), PANT_LINE], extra: Record<string, unknown> = {}) {
  return {
    batch_id: 'b1',
    document_type: 'invoice',
    draft: {
      supplier_name: 'Fiktiva Drycker AB',
      invoice_number: 'SYN-1001',
      invoice_date: '2026-06-10',
      total_ex_moms: '1152.00',
      moms_total: null,
      rounding: null,
      total_to_pay: null,
      lines,
    },
    ...extra,
  }
}

const CHECKED = {
  total_ex_moms: '1152',
  total_given: true,
  lines_sum: '1152',
  difference: '0',
  mismatch: false,
  to_pay_difference: null,
  moms_from_lines: null,
  moms_difference: null,
  lines: [],
  warnings: [],
  will_create: [],
}

const SAVED = {
  id: 'i1',
  supplier_name: 'Fiktiva Drycker AB',
  invoice_number: 'SYN-1001',
  invoice_date: '2026-06-10',
  total_ex_moms: '1152',
  created_at: '2026-06-10T10:00:00Z',
  lines: [],
  lines_sum: '1152',
  difference: '0',
  mismatch: false,
  moms_total: null,
  moms_from_lines: null,
  moms_difference: null,
  rounding: null,
  total_to_pay: null,
  to_pay_difference: null,
}

function serve(extra: Record<string, (r: Request) => Response | Promise<Response>> = {}) {
  return fakeApi({
    'GET /api/auth/me': () => (ended ? apiError(401, 'not_signed_in') : json(ME_WITH_VENUE)),
    'GET /api/units': () => json(UNITS),
    'GET /api/venues/v1/settings': () => json({ auto_add_ingredients: autoAdd, can_change: true }),
    'GET /api/venues/v1/ingredients': () =>
      json([ingredient('Läsk', { id: 'cola', unit_family: 'volume' })]),
    [`GET ${BASE}`]: () => json([]),
    [`GET ${BASE}/i1`]: () => json(SAVED),
    [`POST ${BASE}/check`]: () => json(CHECKED),
    [`POST ${BASE}`]: () => json(SAVED, 201),
    [UPLOAD_KEY]: () => json(answer()),
    ...extra,
  })
}
const UPLOAD_KEY = `POST ${UPLOAD}`

const pdf = () => new File(['%PDF-1.4 fake'], 'faktura.pdf', { type: 'application/pdf' })
const png = () => new File(['png-bytes'], 'foto.png', { type: 'image/png' })

async function openPage() {
  renderApp('/v/v1/invoices/upload')
  return screen.findByRole('heading', { name: 'Läs in en faktura' })
}
async function pick(file: File, label = 'Välj en fil') {
  fireEvent.click(screen.getByLabelText('Jag förstår'))
  fireEvent.change(screen.getByLabelText(label), { target: { files: [file] } })
}
const sent = (requests: Request[], key: string) =>
  requests.filter((r) => `${r.method} ${new URL(r.url).pathname}` === key)

describe('the upload page', () => {
  it('says what happens to the file, in plain words that promise only what we do', async () => {
    serve()
    await openPage()
    expect(screen.getByText(/Vi sparar inte filen eller bilden/)).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/AI-tjänst|leverantör av AI|Anthropic/i)
  })

  it('offers a camera box and a file box, so a phone can do both', async () => {
    serve()
    await openPage()
    const camera = screen.getByLabelText('Ta ett foto')
    expect(camera).toHaveAttribute('capture', 'environment')
    expect(camera.getAttribute('accept')).toBe('image/jpeg,image/png')
    const file = screen.getByLabelText('Välj en fil')
    expect(file).not.toHaveAttribute('capture')
    expect(file.getAttribute('accept')).toContain('application/pdf')
    expect(file.getAttribute('accept')).toContain('image/jpeg')
    expect(file.getAttribute('accept')).toContain('image/png')
  })

  it('needs the notice to be ticked once, then remembers only that yes', async () => {
    serve()
    await openPage()
    expect(screen.getByLabelText('Välj en fil')).toBeDisabled()
    expect(screen.getByLabelText('Ta ett foto')).toBeDisabled()
    expect(screen.getByText('Kryssa i rutan ovan först.')).toBeInTheDocument()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    expect(window.localStorage.getItem(NOTICE_KEY)).toBe('yes')
    cleanup()
    await openPage()
    expect(screen.queryByLabelText('Jag förstår')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Välj en fil')).toBeEnabled()
  })

  it('keeps nothing else in the browser: no draft, no file, no answer', async () => {
    serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    expect(Object.keys(window.localStorage)).toEqual([NOTICE_KEY])
    expect(window.sessionStorage.length).toBe(0)
    const stored = JSON.stringify({ ...window.localStorage })
    expect(stored).not.toMatch(/Fiktiva|Läsk|faktura\.pdf/)
  })

  it('sends the file as the request body: its type, the CSRF header and no file name', async () => {
    const requests = serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const [request] = sent(requests, UPLOAD_KEY)
    expect(request.headers.get('Content-Type')).toBe('application/pdf')
    expect(request.headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(await request.clone().text()).toBe('%PDF-1.4 fake')
    const seen: string[] = [request.url]
    request.headers.forEach((value, name) => seen.push(`${name}: ${value}`))
    const everything = seen.join(' ')
    expect(everything).not.toMatch(/faktura\.pdf|filename/i)
  })

  it('also reads a photo taken with the camera box', async () => {
    const requests = serve()
    await openPage()
    await pick(png(), 'Ta ett foto')
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    expect(sent(requests, UPLOAD_KEY)[0].headers.get('Content-Type')).toBe('image/png')
  })

  it('shows "reading" while it waits, and sends one request even if the file is chosen twice', async () => {
    let finish: (r: Response) => void = () => {}
    const requests = serve({
      [UPLOAD_KEY]: () => new Promise<Response>((resolve) => (finish = resolve)),
    })
    await openPage()
    await pick(pdf())
    expect(await screen.findByRole('status')).toHaveTextContent('Läser av fakturan')
    expect(screen.getByLabelText('Välj en fil')).toBeDisabled()
    finish(json(answer()))
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    expect(sent(requests, UPLOAD_KEY)).toHaveLength(1)
  })
})

describe('the draft after an upload', () => {
  it('opens already filled in, with AI marks on what was read and a blank left blank', async () => {
    serve({ [UPLOAD_KEY]: () => json(answer([draftLine({ packs: null }), PANT_LINE])) })
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const supplier = screen.getByLabelText('Leverantör')
    expect(supplier).toHaveValue('Fiktiva Drycker AB')
    expect(supplier).toHaveAttribute('data-ai', 'true')
    const row = within(screen.getByRole('group', { name: 'Rad 1' }))
    expect(row.getByLabelText('Ingrediens')).toHaveValue('Läsk')
    expect(row.getByLabelText('Antal förpackningar')).toHaveValue('')
    expect(row.getByLabelText('Antal förpackningar')).not.toHaveAttribute('data-ai')
    expect(row.getByLabelText('Antal förpackningar')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeDisabled()
  })

  it('attaches a pant line right under a product to that product', async () => {
    serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const pant = within(screen.getByRole('group', { name: 'Övrig rad 1' }))
    expect(pant.getByLabelText('Gäller')).toHaveValue('1')
  })

  it('offers to create a product nothing matched (setting off)', async () => {
    serve({ [UPLOAD_KEY]: () => json(answer([MILK_LINE])) })
    await openPage()
    await pick(pdf())
    expect(
      await screen.findByRole('button', { name: 'Skapa "Mjölk 1,5%" som ny ingrediens' }),
    ).toBeInTheDocument()
  })

  it('says "made when you save" at once for a product nothing matched (setting on)', async () => {
    autoAdd = true
    serve({ [UPLOAD_KEY]: () => json(answer([MILK_LINE])) })
    await openPage()
    await pick(pdf())
    expect(await screen.findByText(/Skapas när du sparar: "Mjölk 1,5%"/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /som ny ingrediens/ })).not.toBeInTheDocument()
  })

  it('shows what the reading itself noticed under the line', async () => {
    serve({
      [UPLOAD_KEY]: () => json(answer([draftLine({ warnings: ['pack_text_differs'] })])),
    })
    await openPage()
    await pick(pdf())
    expect(await screen.findByRole('note')).toHaveTextContent(/stämmer inte helt/)
  })

  it('shows the own file beside the table, from the browser only', async () => {
    serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)
    const frame = screen.getByTitle('Din fil (visas bara här i webbläsaren)')
    expect(frame).toHaveAttribute('src', 'blob:the-file#view=FitH') // page-width view
    cleanup()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:the-file')
  })

  it('shows a photo as a picture', async () => {
    serve()
    await openPage()
    await pick(png(), 'Ta ett foto')
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const picture = screen.getByRole('img', { name: 'Din fil' })
    expect(picture).toHaveAttribute('src', 'blob:the-file')
    // a click on the picture opens it in a new tab
    expect(picture.closest('a')).toHaveAttribute('href', 'blob:the-file')
    expect(picture.closest('a')).toHaveAttribute('aria-label', 'Öppna filen i en ny flik')
    expect(picture.closest('a')).toHaveAttribute('target', '_blank')
  })

  it('has a link that opens the same file in a new tab', async () => {
    serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const link = screen.getByRole('link', { name: 'Öppna filen i en ny flik' })
    expect(link).toHaveAttribute('href', 'blob:the-file')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link.getAttribute('rel')).toContain('noopener')
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1) // the same address, nothing new, no upload
  })

  it('saves with the batch id, and the saved invoice opens', async () => {
    const requests = serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const save = screen.getByRole('button', { name: 'Spara faktura' })
    await waitFor(() => expect(save).toBeEnabled(), SLOW)
    fireEvent.click(save)
    await waitFor(() => expect(sent(requests, `POST ${BASE}`)).toHaveLength(1), SLOW)
    const body = await sent(requests, `POST ${BASE}`)[0].clone().json()
    expect(body.import_batch_id).toBe('b1')
    expect(body.supplier_name).toBe('Fiktiva Drycker AB')
    expect(body.lines.map((l: { kind: string }) => l.kind)).toEqual(['ingredient', 'pant'])
    expect(body.lines[1].attaches_to_line).toBe(1)
    expect(await screen.findByTestId('address')).toHaveTextContent('/v/v1/invoices/i1')
  })

  it('asks before leaving a draft that is not saved', async () => {
    serve()
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    fireEvent.click(screen.getByRole('link', { name: 'Till fakturorna' }))
    expect(await screen.findByRole('alertdialog')).toBeInTheDocument()
  })
})

describe('nothing to confirm', () => {
  it.each([
    ['credit_note', /kreditnota/],
    ['other', /inte ut som en leverantörsfaktura/],
    ['unreadable', /Vi kunde inte läsa filen/],
  ])('says so for %s and shows no table', async (type, message) => {
    serve({
      [UPLOAD_KEY]: () => json({ batch_id: 'b2', document_type: type, draft: null }),
    })
    await openPage()
    await pick(pdf())
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Spara faktura' })).not.toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: 'Skriv in fakturan för hand i stället' }),
    ).toHaveAttribute('href', '/v/v1/invoices/new')
    expect(screen.getByLabelText('Välj en fil')).toBeEnabled() // and try another file
  })
})

describe('when the upload is refused', () => {
  it.each([
    [413, 'file_too_big', /för stor.*5 MB.*10 MB/],
    [415, 'unsupported_file', /PDF, JPEG eller PNG/],
    [429, 'daily_limit', /20 fakturor/],
    [502, 'extractor_failed', /fungerar inte just nu/],
  ])('%s %s gets a plain sentence', async (status, code, message) => {
    serve({ [UPLOAD_KEY]: () => apiError(status, code) })
    await openPage()
    await pick(pdf())
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByLabelText('Välj en fil')).toBeEnabled()
  })

  it('says it when the server cannot be reached', async () => {
    serve({
      [UPLOAD_KEY]: () => {
        throw new TypeError('network down')
      },
    })
    await openPage()
    await pick(pdf())
    expect(await screen.findByRole('alert')).toBeInTheDocument()
  })

  it('a later good file replaces the message', async () => {
    let first = true
    serve({
      [UPLOAD_KEY]: () => {
        const bad = first
        first = false
        return bad ? apiError(415, 'unsupported_file') : json(answer())
      },
    })
    await openPage()
    await pick(pdf())
    await screen.findByRole('alert')
    fireEvent.change(screen.getByLabelText('Välj en fil'), { target: { files: [pdf()] } })
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('the list page and the signed-out rule', () => {
  it('the invoice list links to the upload page', async () => {
    serve()
    renderApp('/v/v1/invoices')
    const link = await screen.findByRole('link', { name: 'Läs in en faktura (foto eller PDF)' })
    expect(link).toHaveAttribute('href', '/v/v1/invoices/upload')
  })

  it('a session that ended on the upload call goes to the login page', async () => {
    serve({ [UPLOAD_KEY]: NOT_SIGNED_IN })
    await openPage()
    await pick(pdf())
    expect(await screen.findByLabelText('E-postadress', {}, SLOW)).toBeInTheDocument()
  })

  it('a session that ended before the page loads goes to the login page', async () => {
    ended = true
    serve()
    renderApp('/v/v1/invoices/upload')
    expect(await screen.findByLabelText('E-postadress', {}, SLOW)).toBeInTheDocument()
  })

  it('a session that ended on saving an uploaded draft goes to the login page', async () => {
    serve({ [`POST ${BASE}`]: NOT_SIGNED_IN })
    await openPage()
    await pick(pdf())
    await screen.findByRole('heading', { name: 'Kontrollera fakturan' })
    const save = screen.getByRole('button', { name: 'Spara faktura' })
    await waitFor(() => expect(save).toBeEnabled(), SLOW)
    fireEvent.click(save)
    expect(await screen.findByLabelText('E-postadress', {}, SLOW)).toBeInTheDocument()
  })
})
