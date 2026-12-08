import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'
import { setCsrfToken } from './client'
import { ApiError } from './errors'

// Throws away everything the app has fetched, except "me" (who is signed in). Query keys contain
// the venue id and other people's data, so after a sign-out nothing from the old session may stay.
export function forgetEverythingExceptMe(client: QueryClient) {
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' })
}

// One place that decides what happens when ANY request is answered "not signed in" (the session
// ended, or was ended in another tab): forget the cached data, drop the CSRF value, and ask the
// API who we are now. The answer (nobody) sends the person to the login page.
//
// It never acts on the "me" query itself: a signed-out "me" is a normal answer (fetchMe turns it
// into null), and reacting to it would ask again, and again, forever.
function handleError(client: QueryClient, error: unknown, queryKey?: readonly unknown[]) {
  if (!(error instanceof ApiError) || error.code !== 'not_signed_in') return
  if (queryKey?.[0] === 'me') return
  setCsrfToken(null)
  forgetEverythingExceptMe(client)
  void client.invalidateQueries({ queryKey: ['me'] })
}

// Only a lost connection is worth trying again (twice). Any other answer is final: asking again
// would not change it, and "not signed in" must never be repeated.
function retryOnlyNetwork(failureCount: number, error: unknown) {
  return error instanceof ApiError && error.code === 'network' && failureCount < 2
}

// `retries: false` is for tests, where a failure must show at once.
export function createQueryClient({ retries = true }: { retries?: boolean } = {}): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => handleError(client, error, query.queryKey),
    }),
    mutationCache: new MutationCache({ onError: (error) => handleError(client, error) }),
    defaultOptions: { queries: { retry: retries ? retryOnlyNetwork : false } },
  })
  return client
}
