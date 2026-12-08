import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { call } from './call'
import { api } from './client'
import { ApiError, codeFromError } from './errors'
import type { components } from './schema'

export type Suggestion = components['schemas']['SuggestionOut']
export type Match = components['schemas']['MatchOut']

const listKey = (venueId: string) => ['matches', venueId, 'list'] as const

// Asks which kind (and, for a text confirmed before, which ingredient) a line text means.
// It only reads and saves nothing, so a failure is quietly ignored by the form: suggestions
// are a help, never a requirement.
export function useSuggest(venueId: string) {
  return useMutation({
    mutationFn: async (texts: string[]) => {
      const { data, error } = await call(() =>
        api.POST('/api/venues/{venue_id}/invoices/suggest', {
          params: { path: { venue_id: venueId } },
          body: { texts },
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data.suggestions
    },
  })
}

export function useMatches(venueId: string) {
  return useQuery({
    queryKey: listKey(venueId),
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/match-memory', {
          params: { path: { venue_id: venueId } },
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}

export function useForgetMatch(venueId: string) {
  const queryClient = useQueryClient()
  const refresh = () => queryClient.invalidateQueries({ queryKey: listKey(venueId) })
  return useMutation({
    mutationFn: async (id: string) => {
      const { error, response } = await call(() =>
        api.DELETE('/api/venues/{venue_id}/match-memory/{memory_id}', {
          params: { path: { venue_id: venueId, memory_id: id } },
        }),
      )
      if (!response.ok) throw new ApiError(codeFromError(error))
    },
    onSuccess: refresh,
    onError: refresh, // "not found" means it is gone already: show the truth
  })
}
