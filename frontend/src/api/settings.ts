import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { call } from './call'
import { api } from './client'
import { ApiError, codeFromError } from './errors'
import type { components } from './schema'

export type VenueSettings = components['schemas']['SettingsOut']

const key = (venueId: string) => ['settings', venueId] as const

// The venue's settings (for now: add new ingredients automatically from invoices).
export function useSettings(venueId: string) {
  return useQuery({
    queryKey: key(venueId),
    retry: false,
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/settings', { params: { path: { venue_id: venueId } } }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}

export function useChangeSettings(venueId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (autoAdd: boolean) => {
      const { data, error } = await call(() =>
        api.PUT('/api/venues/{venue_id}/settings', {
          params: { path: { venue_id: venueId } },
          body: { auto_add_ingredients: autoAdd },
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
    onSuccess: (data) => queryClient.setQueryData(key(venueId), data),
  })
}
