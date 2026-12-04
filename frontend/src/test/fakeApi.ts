import { vi } from 'vitest'

// A pretend API for tests. Give it an answer per "METHOD /path"; it records every request so
// tests can check what was sent (for example the CSRF header).
type Answer = () => Response

export function fakeApi(answers: Record<string, Answer>) {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (request: Request) => {
      requests.push(request)
      const key = `${request.method} ${new URL(request.url).pathname}`
      const answer = answers[key]
      if (!answer) throw new Error(`No fake answer for ${key}`)
      return answer()
    }),
  )
  return requests
}

export function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export function apiError(status: number, code: string) {
  return json({ detail: { code } }, status)
}

export const ME = {
  user: { id: 'u1', email: 'anna@example.com', name: null },
  venues: [],
  csrf_token: 'csrf-123',
}

export const ME_WITH_VENUE = {
  ...ME,
  venues: [{ id: 'v1', name: 'Baren', role: 'owner' }],
}
