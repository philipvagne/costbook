import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setCsrfToken } from './api/client'
import i18n from './i18n'
import en from './i18n/en.json'
import sv from './i18n/sv.json'
import { stockholmToday } from './lib/format'
import {
  apiError,
  currentPrice,
  fakeApi,
  ingredient,
  json,
  ME_WITH_VENUE,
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

type Post = () => Response

// A pretend API with an empty list (so the form is open) and the given answer to "save".
function serve(post: Post, list: () => unknown[] = () => []) {
  return fakeApi({
    'GET /api/auth/me': () => json(ME_WITH_VENUE),
    'GET /api/units': () => json(UNITS),
    'GET /api/venues/v1/ingredients': () => json(list()),
    'POST /api/venues/v1/ingredients': post,
  })
}

const posts = (requests: Request[]) => requests.filter((r) => r.method === 'POST')
const sentBody = (requests: Request[]) => posts(requests).at(-1)!.clone().json()

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

async function openForm() {
  renderApp('/v/v1/ingredients')
  return screen.findByLabelText('Namn')
}

function showPrice() {
  fireEvent.click(screen.getByLabelText('Lägg till pris nu'))
}

const save = () => fireEvent.click(screen.getByRole('button', { name: 'Spara' }))

describe('opening the form', () => {
  it('is open at once when there are no ingredients', async () => {
    serve(() => json(ingredient('x'), 201))
    expect(await openForm()).toBeInTheDocument()
  })

  it('waits behind a button when there are ingredients', async () => {
    serve(
      () => json(ingredient('x'), 201),
      () => [ingredient('Vodka')],
    )
    renderApp('/v/v1/ingredients')
    fireEvent.click(await screen.findByRole('button', { name: 'Ny ingrediens' }))
    expect(await screen.findByLabelText('Namn')).toBeInTheDocument()
  })
})

describe('saving', () => {
  it('sends just the name and kind, with the CSRF header, then clears and refreshes', async () => {
    let listed: unknown[] = []
    const requests = serve(
      () => {
        listed = [ingredient('Vodka')]
        return json(ingredient('Vodka'), 201)
      },
      () => listed,
    )
    await openForm()
    type('Namn', '  Vodka ')
    save()
    expect(await screen.findByText('Sparat: Vodka')).toBeInTheDocument()
    expect(await sentBody(requests)).toEqual({ name: 'Vodka', unit_family: 'volume' })
    expect(posts(requests)[0].headers.get('X-CSRF-Token')).toBe('csrf-123')
    expect(screen.getByLabelText('Namn')).toHaveValue('')
    expect(screen.getByLabelText('Namn')).toHaveFocus()
    // The list was fetched again and now has the new ingredient.
    expect(await screen.findByRole('listitem')).toHaveTextContent('Vodka')
  })

  it('does nothing while the name is empty', async () => {
    serve(() => json(ingredient('x'), 201))
    await openForm()
    expect(screen.getByRole('button', { name: 'Spara' })).toBeDisabled()
  })

  it('sends the first price as text, with the unit and the date', async () => {
    const requests = serve(() =>
      json(ingredient('Vodka', { current_price: currentPrice('445.71', '445.7142857') }), 201),
    )
    await openForm()
    type('Namn', 'Vodka')
    showPrice()
    type('Vad kostade det? (kr, utan moms)', '312,50')
    type('Antal förpackningar', '1')
    type('Storlek på en förpackning', '70')
    save()
    expect(await screen.findByText('Sparat: Vodka · 445,71 kr per l')).toBeInTheDocument()
    expect(await sentBody(requests)).toEqual({
      name: 'Vodka',
      unit_family: 'volume',
      first_price: {
        price: '312,50',
        packs: '1',
        pack_size: '70',
        pack_unit: 'cl',
        effective_on: stockholmToday(),
      },
    })
  })

  it('drops a separator left at the end of a number when sending', async () => {
    const requests = serve(() => json(ingredient('Vodka'), 201))
    await openForm()
    type('Namn', 'Vodka')
    showPrice()
    type('Vad kostade det? (kr, utan moms)', '312,')
    type('Antal förpackningar', '2.')
    type('Storlek på en förpackning', '5,')
    save()
    await screen.findByText('Sparat: Vodka')
    const body = await sentBody(requests)
    expect(body.first_price).toMatchObject({ price: '312', packs: '2', pack_size: '5' })
  })

  it('keeps the kind and the date after saving and clears the rest', async () => {
    serve(() => json(ingredient('Mjöl', { unit_family: 'weight' }), 201))
    await openForm()
    fireEvent.click(screen.getByLabelText('Vikt'))
    showPrice()
    type('Namn', 'Mjöl')
    type('Vad kostade det? (kr, utan moms)', '40')
    type('Antal förpackningar', '1')
    type('Storlek på en förpackning', '2')
    type('Datum', '2026-01-05')
    save()
    await screen.findByText(/Sparat: Mjöl/)
    expect(screen.getByLabelText('Vikt')).toBeChecked()
    expect(screen.getByLabelText('Datum')).toHaveValue('2026-01-05')
    expect(screen.getByLabelText('Namn')).toHaveValue('')
    expect(screen.getByLabelText('Vad kostade det? (kr, utan moms)')).toHaveValue('')
    expect(screen.getByLabelText('Antal förpackningar')).toHaveValue('')
    expect(screen.getByLabelText('Storlek på en förpackning')).toHaveValue('')
    expect(screen.getByLabelText('Enhet')).toHaveValue('kg') // the default again
  })

  it('sends only once when the button is pressed twice', async () => {
    const requests = serve(() => json(ingredient('Vodka'), 201))
    await openForm()
    type('Namn', 'Vodka')
    const button = screen.getByRole('button', { name: 'Spara' })
    fireEvent.click(button)
    fireEvent.click(button)
    await screen.findByText('Sparat: Vodka')
    expect(posts(requests)).toHaveLength(1)
  })
})

describe('while a save is on its way', () => {
  it('locks the fields, and still finishes and can save again afterwards', async () => {
    let answer: (response: Response) => void = () => {}
    const slow = new Promise<Response>((resolve) => (answer = resolve))
    let first = true
    const requests = serve(() => {
      if (first) {
        first = false
        return slow as unknown as Response
      }
      return json(ingredient('Gin'), 201)
    })
    await openForm()
    type('Namn', 'Vodka')
    save()
    await waitFor(() => expect(screen.getByLabelText('Namn')).toBeDisabled())
    type('Namn', 'Vodka2') // ignored: a typed letter must not disturb the request on its way
    expect(screen.getByLabelText('Namn')).toHaveValue('Vodka')
    answer(json(ingredient('Vodka'), 201))
    expect(await screen.findByText('Sparat: Vodka')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText('Namn')).toHaveFocus())
    type('Namn', 'Gin')
    save()
    expect(await screen.findByText('Sparat: Gin')).toBeInTheDocument()
    expect(posts(requests)).toHaveLength(2)
  })
})

describe('an error that arrives while the form is locked', () => {
  it('still puts the cursor in the field it is about', async () => {
    let answer: (response: Response) => void = () => {}
    const slow = new Promise<Response>((resolve) => (answer = resolve))
    serve(() => slow as unknown as Response)
    await openForm()
    type('Namn', 'Vodka')
    save()
    await waitFor(() => expect(screen.getByLabelText('Namn')).toBeDisabled())
    answer(apiError(409, 'duplicate_ingredient_name'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Du har redan en ingrediens')
    await waitFor(() => expect(screen.getByLabelText('Namn')).toHaveFocus())
    expect(screen.getByLabelText('Namn')).not.toBeDisabled()
  })
})

describe('typing', () => {
  it('gives a specific hint for a space inside a number, and no error', async () => {
    const requests = serve(() => json(ingredient('x'), 201))
    await openForm()
    showPrice()
    type('Vad kostade det? (kr, utan moms)', '1 250')
    expect(screen.getByText(/Skriv utan mellanslag/)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
    type('Vad kostade det? (kr, utan moms)', '1250')
    expect(screen.queryByText(/Skriv utan mellanslag/)).toBeNull()
    expect(posts(requests)).toHaveLength(0)
  })

  it('says nothing about "5," while it is being typed', async () => {
    serve(() => json(ingredient('x'), 201))
    await openForm()
    showPrice()
    type('Vad kostade det? (kr, utan moms)', '5,')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByText(/Skriv utan mellanslag/)).toBeNull()
  })

  it('offers only the units of the chosen kind and resets a unit that no longer fits', async () => {
    serve(() => json(ingredient('x'), 201))
    await openForm()
    showPrice()
    const options = () =>
      within(screen.getByLabelText('Enhet'))
        .getAllByRole('option')
        .map((o) => o.textContent)
    expect(options()).toEqual(['ml', 'cl', 'dl', 'l'])
    expect(screen.getByLabelText('Enhet')).toHaveValue('cl')
    type('Enhet', 'l')
    fireEvent.click(screen.getByLabelText('Vikt'))
    expect(options()).toEqual(['g', 'kg'])
    expect(screen.getByLabelText('Enhet')).toHaveValue('kg')
    fireEvent.click(screen.getByLabelText('Antal'))
    expect(options()).toEqual(['styck'])
    expect(screen.getByLabelText('Enhet')).toHaveValue('piece')
    expect(screen.getByText(/Köper du till exempel citroner per kilo/)).toBeInTheDocument()
  })

  it('does not allow a date after today in Stockholm', async () => {
    serve(() => json(ingredient('x'), 201))
    await openForm()
    showPrice()
    expect(screen.getByLabelText('Datum')).toHaveAttribute('max', stockholmToday())
    expect(screen.getByLabelText('Datum')).toHaveValue(stockholmToday())
  })
})

// Each code the ingredient routes can answer. A code about one field is shown at that field,
// the cursor goes there, and the message is tied to it for screen readers.
const FIELD_ERRORS: [string, number, string][] = [
  ['invalid_ingredient_name', 422, 'Namn'],
  ['duplicate_ingredient_name', 409, 'Namn'],
  ['invalid_price', 422, 'Vad kostade det? (kr, utan moms)'],
  ['invalid_amount', 422, 'Vad kostade det? (kr, utan moms)'],
  ['invalid_packs', 422, 'Antal förpackningar'],
  ['invalid_pack_size', 422, 'Storlek på en förpackning'],
  ['unit_not_in_family', 422, 'Enhet'],
  ['invalid_date', 422, 'Datum'],
  ['date_in_future', 422, 'Datum'],
]
const GENERAL_ERRORS: [string, number][] = [
  ['ingredient_archived', 409],
  ['not_found', 404],
  ['invalid_request', 422],
]

describe('errors', () => {
  async function submitWith(code: string, status: number) {
    serve(() => apiError(status, code))
    await openForm()
    type('Namn', 'Vodka')
    showPrice()
    save()
  }

  it.each(FIELD_ERRORS)(
    '%s is shown at its field, which gets the cursor',
    async (code, status, label) => {
      await submitWith(code, status)
      const message = await screen.findByRole('alert')
      expect(message).toHaveTextContent((sv.errors as Record<string, string>)[code])
      const field = screen.getByLabelText(label)
      expect(field).toHaveAttribute('aria-invalid', 'true')
      expect(field.getAttribute('aria-describedby')).toContain(message.id)
      await waitFor(() => expect(field).toHaveFocus())
    },
  )

  it.each(GENERAL_ERRORS)('%s is shown at the top of the form', async (code, status) => {
    await submitWith(code, status)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      (sv.errors as Record<string, string>)[code],
    )
    expect(document.querySelector('[aria-invalid]')).toBeNull()
  })

  it('shows a lost connection in a friendly way', async () => {
    fakeApi({
      'GET /api/auth/me': () => json(ME_WITH_VENUE),
      'GET /api/units': () => json(UNITS),
      'GET /api/venues/v1/ingredients': () => json([]),
      'POST /api/venues/v1/ingredients': () => {
        throw new TypeError('Failed to fetch')
      },
    })
    await openForm()
    type('Namn', 'Vodka')
    save()
    expect(await screen.findByRole('alert')).toHaveTextContent('Vi kan inte nå servern')
  })

  it('uses the English sentence in English, and the message goes away when typing again', async () => {
    await act(() => i18n.changeLanguage('en'))
    serve(() => apiError(409, 'duplicate_ingredient_name'))
    renderApp('/v/v1/ingredients')
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: 'Vodka' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(en.errors.duplicate_ingredient_name)
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Vodka 2' } })
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  })

  it('goes to the login page when the session has ended', async () => {
    let signedIn = true
    fakeApi({
      'GET /api/auth/me': () => (signedIn ? json(ME_WITH_VENUE) : apiError(401, 'not_signed_in')),
      // Like the real API: once the session is gone, everything answers 401.
      'GET /api/units': () => (signedIn ? json(UNITS) : apiError(401, 'not_signed_in')),
      'GET /api/venues/v1/ingredients': () =>
        signedIn ? json([]) : apiError(401, 'not_signed_in'),
      'POST /api/venues/v1/ingredients': () => {
        signedIn = false
        return apiError(401, 'not_signed_in')
      },
    })
    const { client } = renderApp('/v/v1/ingredients')
    fireEvent.change(await screen.findByLabelText('Namn'), { target: { value: 'Vodka' } })
    save()
    expect(await screen.findByLabelText('E-postadress')).toBeInTheDocument()
    // The refused save also threw away what was fetched earlier: nothing but "who am I" holds
    // data any more. (Pages still on screen may have asked again, and got nothing.)
    await waitFor(() => {
      const withData = client
        .getQueryCache()
        .getAll()
        .filter((q) => q.queryKey[0] !== 'me' && q.state.data !== undefined)
      expect(withData).toEqual([])
    })
  })
})
