import { QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from './api/queryClient'
import { setCsrfToken } from './api/client'
import type { Units } from './api/ingredients'
import { useCreateIngredient } from './api/ingredients'
import { useCheckInvoice, useSaveInvoice } from './api/invoices'
import { useSuggest } from './api/matches'
import InvoiceReview, { type InitialDraft } from './components/InvoiceReview'
import i18n from './i18n'
import { emptyHeader, emptyItem, emptyOther } from './lib/invoiceReview'
import { fakeApi, ingredient, json, UNITS } from './test/fakeApi'

// The review screen on its own, given a draft that "the AI" filled in (the upload comes in M3.5,
// so this is how the AI marks are proven now), and the guard against leaving unsaved work.

beforeEach(async () => {
  await act(() => i18n.changeLanguage('sv'))
  setCsrfToken('csrf-123')
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const COLA = ingredient('Läsk', { id: 'cola', unit_family: 'volume' })
const FLOUR = ingredient('Mjöl', { id: 'flour', unit_family: 'weight' })
const BASE = '/api/venues/v1/invoices'

function Harness({ initial }: { initial?: InitialDraft }) {
  const check = useCheckInvoice('v1')
  const save = useSaveInvoice('v1')
  const suggest = useSuggest('v1')
  const createIngredient = useCreateIngredient('v1')
  return (
    <InvoiceReview
      initial={initial}
      venueId="v1"
      check={check}
      save={save}
      suggest={suggest}
      createIngredient={createIngredient}
      ingredients={[COLA, FLOUR] as never}
      units={UNITS as Units}
      today="2026-12-09"
    />
  )
}

function open(initial?: InitialDraft) {
  const router = createMemoryRouter(
    [
      { path: '/', element: <Harness initial={initial} /> },
      { path: '/elsewhere', element: <p>Annan sida</p> },
      { path: '/v/v1/invoices/:id', element: <p>Sparad faktura</p> },
    ],
    { initialEntries: ['/'] },
  )
  render(
    <QueryClientProvider client={createQueryClient({ retries: false })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

// A draft as the AI might hand it over: everything read is marked; one amount it could not read.
const header = {
  ...emptyHeader('2026-12-09'),
  supplier: 'Dryckesgrossisten AB',
  number: '2026-0042',
  date: '2026-06-10',
  totalExMoms: '1152',
}
const FIRST = {
  ...emptyItem(1),
  ingredientText: 'Läsk',
  text: 'Läsk 24x33cl',
  packs: '96',
  size: '33',
  total: '1056',
}
const SECOND = { ...emptyItem(2), ingredientText: 'Mjöl', size: '5', unit: 'kg', total: '100' } // packs: blank
const PANT = { ...emptyOther(3), kind: 'pant' as const, text: 'Pant', total: '96', attachesTo: '1' }
const AI_DRAFT: InitialDraft = {
  header,
  items: [FIRST, SECOND],
  others: [PANT],
  marks: [
    'h:supplier',
    'h:totalExMoms',
    'i:1:ingredient',
    'i:1:packs',
    'i:1:total',
    'i:2:size',
    'o:3:kind',
    'o:3:total',
  ],
}

const group = (name: string) => within(screen.getByRole('group', { name }))
const hint = 'Läst av AI, kontrollera'

describe('a draft read by the AI', () => {
  it('marks what the AI filled in, with the word AI and a sentence for a screen reader', () => {
    fakeApi({})
    open(AI_DRAFT)
    const supplier = screen.getByLabelText('Leverantör')
    expect(supplier).toHaveAttribute('data-ai', 'true')
    const hintId = supplier.getAttribute('aria-describedby')!
    expect(document.getElementById(hintId)).toHaveTextContent(hint)
    expect(group('Rad 1').getByLabelText('Antal förpackningar')).toHaveAttribute('data-ai', 'true')
    expect(screen.getAllByText('AI', { selector: '[aria-hidden="true"]' }).length).toBeGreaterThan(
      5,
    )
    // what the AI did not fill in has no mark, and neither has a box nobody marked
    expect(screen.getByLabelText('Fakturanummer')).not.toHaveAttribute('data-ai')
    expect(screen.getByText(/Rutor med gul bakgrund och ordet AI/)).toBeInTheDocument()
  })

  it('frames a blank the AI left in red at once, without the person visiting it', () => {
    fakeApi({})
    open(AI_DRAFT)
    const packs = group('Rad 2').getByLabelText('Antal förpackningar')
    expect(packs).toHaveAttribute('aria-invalid', 'true')
    expect(group('Rad 2').getByText('Fyll i den här rutan.')).toBeInTheDocument()
    expect(group('Rad 1').getByLabelText('Antal förpackningar')).not.toHaveAttribute('aria-invalid')
    // and the first thing missing is what Save says
    expect(screen.getByText(/rad 2: fyll i antal förpackningar/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Spara faktura' })).toBeDisabled()
  })

  it('takes a mark away when the person touches that box, and only that box', () => {
    fakeApi({})
    open(AI_DRAFT)
    fireEvent.change(screen.getByLabelText('Leverantör'), { target: { value: 'Grossisten' } })
    expect(screen.getByLabelText('Leverantör')).not.toHaveAttribute('data-ai')
    expect(screen.getByLabelText(/Totalt utan moms/)).toHaveAttribute('data-ai', 'true')
  })

  it('"I have checked" clears one line, "Everything looks right" clears all', () => {
    fakeApi({})
    open(AI_DRAFT)
    fireEvent.click(screen.getByRole('button', { name: 'Jag har kollat rad 1' }))
    expect(group('Rad 1').getByLabelText('Antal förpackningar')).not.toHaveAttribute('data-ai')
    expect(group('Rad 2').getByLabelText('Storlek per förpackning')).toHaveAttribute(
      'data-ai',
      'true',
    )
    expect(screen.queryByRole('button', { name: 'Jag har kollat rad 1' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Allt ser rätt ut' }))
    expect(document.querySelectorAll('[data-ai="true"]')).toHaveLength(0)
    expect(screen.queryByRole('button', { name: 'Allt ser rätt ut' })).not.toBeInTheDocument()
    expect(screen.queryByText(hint)).not.toBeInTheDocument()
  })

  it('clears the mark of an other line row with its own button', () => {
    fakeApi({})
    open(AI_DRAFT)
    fireEvent.click(screen.getByRole('button', { name: 'Jag har kollat övrig rad 1' }))
    expect(group('Övrig rad 1').getByLabelText('Typ av rad')).not.toHaveAttribute('data-ai')
  })

  it('sends nothing to the API until the person decides, and a manual draft shows no marks', () => {
    const requests = fakeApi({})
    open()
    expect(document.querySelectorAll('[data-ai="true"]')).toHaveLength(0)
    expect(requests).toHaveLength(0)
  })
})

describe('leaving with an unsaved draft', () => {
  it('lets a screen nobody touched go without a question, and does not warn the browser', async () => {
    fakeApi({})
    const router = open()
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(false)
    await act(() => router.navigate('/elsewhere'))
    expect(screen.getByText('Annan sida')).toBeInTheDocument()
  })

  it('asks first once something was typed; "stay" keeps the draft, "leave" goes', async () => {
    fakeApi({})
    const router = open()
    fireEvent.change(screen.getByLabelText('Leverantör'), { target: { value: 'Grossisten' } })
    await act(() => router.navigate('/elsewhere'))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Du har inte sparat fakturan. Lämna ändå?')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Stanna kvar' }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Leverantör')).toHaveValue('Grossisten') // still there
    await act(() => router.navigate('/elsewhere'))
    fireEvent.click(await screen.findByRole('button', { name: 'Lämna ändå' }))
    expect(await screen.findByText('Annan sida')).toBeInTheDocument()
  })

  it('also asks the browser before the tab is closed, only while there is unsaved work', () => {
    fakeApi({})
    open()
    fireEvent.change(screen.getByLabelText('Leverantör'), { target: { value: 'G' } })
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
  })

  it('counts a draft from the AI as unsaved from the start', async () => {
    fakeApi({})
    const router = open(AI_DRAFT)
    await act(() => router.navigate('/elsewhere'))
    expect(await screen.findByRole('alertdialog')).toBeInTheDocument()
  })

  it('does not ask after a successful save', async () => {
    fakeApi({
      [`POST ${BASE}`]: () => json({ id: 'i9' }, 201),
      [`POST ${BASE}/check`]: () =>
        json({
          total_ex_moms: '1056',
          total_given: true,
          lines_sum: '1056',
          difference: '0',
          mismatch: false,
          to_pay_difference: null,
          moms_from_lines: null,
          moms_difference: null,
          lines: [],
          warnings: [],
          will_create: [],
        }),
    })
    const router = open()
    const type = (label: string | RegExp, value: string) =>
      fireEvent.change(screen.getByLabelText(label), { target: { value } })
    type('Leverantör', 'Grossisten')
    type('Ingrediens', 'Läsk')
    type('Antal förpackningar', '96')
    type('Storlek per förpackning', '33')
    type(/Radens belopp/, '1056')
    fireEvent.click(screen.getByRole('button', { name: 'Spara faktura' }))
    expect(await screen.findByText('Sparad faktura')).toBeInTheDocument()
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    await waitFor(() => expect(router.state.location.pathname).toBe('/v/v1/invoices/i9'))
  })
})
