import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './client'
import { ApiError, codeFromError } from './errors'

export const MAX_VENUE_NAME_LENGTH = 100 // the API enforces the same limit

export function useCreateVenue() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (name: string) => {
      let result
      try {
        result = await api.POST('/api/venues', { body: { name } })
      } catch {
        throw new ApiError('network')
      }
      if (!result.data) throw new ApiError(codeFromError(result.error))
      return result.data
    },
    // Returning the promise makes the mutation wait until "me" is refreshed, so the new venue
    // is already in the list when the page moves on.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['me'] }),
  })
}

// One of my venues. For someone else's venue the API answers 404, shown as "not found".
export function useVenue(venueId: string) {
  return useQuery({
    queryKey: ['venue', venueId],
    retry: false,
    queryFn: async () => {
      let result
      try {
        result = await api.GET('/api/venues/{venue_id}', {
          params: { path: { venue_id: venueId } },
        })
      } catch {
        throw new ApiError('network')
      }
      if (!result.data) throw new ApiError(codeFromError(result.error))
      return result.data
    },
  })
}
