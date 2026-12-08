import { ApiError } from './errors'

// Runs a request and turns "could not reach the server" into the same ApiError as an API error,
// so screens only ever deal with ApiError (code "network" means no answer at all).
export async function call<T>(
  run: () => Promise<{ data?: T; error?: unknown; response: Response }>,
) {
  try {
    return await run()
  } catch {
    throw new ApiError('network')
  }
}
