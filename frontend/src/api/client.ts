import createClient, { type Middleware } from 'openapi-fetch'
import type { paths } from './schema'

// The CSRF value lives only in this variable (memory). It is NOT put in localStorage or a
// cookie JavaScript can read: after a page reload we ask the API for it again (GET /api/auth/me).
let csrfToken: string | null = null

export function setCsrfToken(token: string | null) {
  csrfToken = token
}

const SAFE_METHODS = ['GET', 'HEAD', 'OPTIONS']

// Middleware runs on every request. This one adds the CSRF header to everything that changes data.
const addCsrfHeader: Middleware = {
  onRequest({ request }) {
    if (csrfToken && !SAFE_METHODS.includes(request.method)) {
      request.headers.set('X-CSRF-Token', csrfToken)
    }
    return request
  },
}

// openapi-fetch checks every path, body and answer against the generated types in schema.d.ts.
// `fetch` is looked up on each call (not once at start-up) so tests can replace it.
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
})
api.use(addCsrfHeader)
