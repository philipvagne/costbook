import type { components } from './schema'

// This type is generated from the API's OpenAPI description (npm run gen:api).
// We never write API types by hand, so the screen and the API cannot drift apart.
export type Health = components['schemas']['Health']

export async function fetchHealth(): Promise<Health> {
  const response = await fetch('/api/health')
  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`)
  }
  return response.json()
}
