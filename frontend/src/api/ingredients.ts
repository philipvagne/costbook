import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { call } from './call'
import { api } from './client'
import { ApiError, codeFromError } from './errors'
import type { components } from './schema'

export type Ingredient = components['schemas']['IngredientOut']
export type NewIngredient = components['schemas']['IngredientCreate']
export type Units = components['schemas']['UnitsOut']

export const MAX_INGREDIENT_NAME_LENGTH = 100 // the API enforces the same limit

// Which units exist and which kind each belongs to. The browser never keeps its own list.
export function useUnits() {
  return useQuery({
    queryKey: ['units'],
    staleTime: Infinity, // never changes while the app runs
    queryFn: async () => {
      const { data, error } = await call(() => api.GET('/api/units'))
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}

// The venue's ingredients with their current prices. The venue id is part of the key, so one
// venue's list can never be shown for another.
export function useIngredients(venueId: string) {
  return useQuery({
    queryKey: ['ingredients', venueId],
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/ingredients', {
          params: { path: { venue_id: venueId } },
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}

export function useCreateIngredient(venueId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: NewIngredient) => {
      const { data, error } = await call(() =>
        api.POST('/api/venues/{venue_id}/ingredients', {
          params: { path: { venue_id: venueId } },
          body,
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
    // Returning the promise makes the mutation wait until the list is fresh.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['ingredients', venueId] }),
  })
}
