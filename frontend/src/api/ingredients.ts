import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { call } from './call'
import { api } from './client'
import { ApiError, codeFromError } from './errors'
import type { components } from './schema'

export type Ingredient = components['schemas']['IngredientOut']
export type NewIngredient = components['schemas']['IngredientCreate']
export type Units = components['schemas']['UnitsOut']
export type IngredientDetail = components['schemas']['IngredientDetailOut']
export type PriceRow = components['schemas']['PriceOut']
export type NewPrice = components['schemas']['PriceIn']
export type IngredientChange = components['schemas']['IngredientPatch']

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

// Every ingredient query lives under ['ingredients', venueId, ...]. One invalidation of that
// prefix refreshes the list, the list with archived ones, and every detail page. The venue id is
// part of the key, so one venue's data can never be shown for another.
const listKey = (venueId: string, includeArchived: boolean) =>
  ['ingredients', venueId, 'list', includeArchived] as const
const detailKey = (venueId: string, id: string) => ['ingredients', venueId, 'detail', id] as const

function useRefreshIngredients(venueId: string) {
  const queryClient = useQueryClient()
  // Returning the promise makes a mutation wait until the screens hold fresh data.
  return () => queryClient.invalidateQueries({ queryKey: ['ingredients', venueId] })
}

// The venue's ingredients with their current prices. Archived ones only when asked for.
export function useIngredients(venueId: string, includeArchived = false) {
  return useQuery({
    queryKey: listKey(venueId, includeArchived),
    // Switching "show archived" keeps the old list on screen until the new one arrives, so the
    // page (and a half-filled form on it) does not flash back to "loading".
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/ingredients', {
          params: {
            path: { venue_id: venueId },
            query: { include_archived: includeArchived },
          },
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}

// One ingredient with its whole price history, newest first.
export function useIngredient(venueId: string, id: string) {
  return useQuery({
    queryKey: detailKey(venueId, id),
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/ingredients/{ingredient_id}', {
          params: { path: { venue_id: venueId, ingredient_id: id } },
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}

export function useCreateIngredient(venueId: string) {
  const refresh = useRefreshIngredients(venueId)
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
    onSuccess: refresh,
  })
}

// Rename, archive or restore (at least one of them).
export function useChangeIngredient(venueId: string, id: string) {
  const refresh = useRefreshIngredients(venueId)
  return useMutation({
    mutationFn: async (body: IngredientChange) => {
      const { data, error } = await call(() =>
        api.PATCH('/api/venues/{venue_id}/ingredients/{ingredient_id}', {
          params: { path: { venue_id: venueId, ingredient_id: id } },
          body,
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
    onSuccess: refresh,
  })
}

export function useAddPrice(venueId: string, id: string) {
  const refresh = useRefreshIngredients(venueId)
  return useMutation({
    mutationFn: async (body: NewPrice) => {
      const { data, error } = await call(() =>
        api.POST('/api/venues/{venue_id}/ingredients/{ingredient_id}/prices', {
          params: { path: { venue_id: venueId, ingredient_id: id } },
          body,
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
    // Also after a refused add (for example "archived in another tab"), so the page shows the
    // truth next to the error message.
    onSuccess: refresh,
    onError: refresh,
  })
}

export function useDeletePrice(venueId: string, id: string) {
  const refresh = useRefreshIngredients(venueId)
  return useMutation({
    mutationFn: async (priceId: string) => {
      const { error, response } = await call(() =>
        api.DELETE('/api/venues/{venue_id}/ingredients/{ingredient_id}/prices/{price_id}', {
          params: { path: { venue_id: venueId, ingredient_id: id, price_id: priceId } },
        }),
      )
      if (!response.ok) throw new ApiError(codeFromError(error))
    },
    onSuccess: refresh,
    // "Not found" means it is gone already (deleted elsewhere): refresh to show the truth.
    onError: refresh,
  })
}
