import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { call } from './call'
import { api } from './client'
import { ApiError, codeFromError, problemsFromError } from './errors'
import type { components } from './schema'

export type InvoiceDraft = components['schemas']['InvoiceIn']
export type InvoiceToSave = components['schemas']['InvoiceConfirm']
export type LineDraft = components['schemas']['LineIn']
export type CheckAnswer = components['schemas']['CheckOut']
export type InvoiceSummary = components['schemas']['InvoiceSummaryOut']
export type Invoice = components['schemas']['InvoiceOut']
export type InvoiceLine = components['schemas']['LineOut']

// Every invoice query lives under ['invoices', venueId, ...], like the ingredients.
const listKey = (venueId: string) => ['invoices', venueId, 'list'] as const
const oneKey = (venueId: string, id: string) => ['invoices', venueId, 'one', id] as const

// Turns an API error into an ApiError (with the list of problems for a draft that is wrong).
function fail(error: unknown): never {
  throw new ApiError(codeFromError(error), problemsFromError(error))
}

export function useInvoices(venueId: string) {
  return useQuery({
    queryKey: listKey(venueId),
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/invoices', { params: { path: { venue_id: venueId } } }),
      )
      return data ?? fail(error)
    },
  })
}

export function useInvoice(venueId: string, id: string) {
  return useQuery({
    queryKey: oneKey(venueId, id),
    retry: false,
    queryFn: async () => {
      const { data, error } = await call(() =>
        api.GET('/api/venues/{venue_id}/invoices/{invoice_id}', {
          params: { path: { venue_id: venueId, invoice_id: id } },
        }),
      )
      return data ?? fail(error)
    },
  })
}

// "Check" asks the API to look over a draft and work out the sums. Nothing is saved.
export function useCheckInvoice(venueId: string) {
  return useMutation({
    mutationFn: async (body: InvoiceDraft) => {
      const { data, error } = await call(() =>
        api.POST('/api/venues/{venue_id}/invoices/check', {
          params: { path: { venue_id: venueId } },
          body,
        }),
      )
      return data ?? fail(error)
    },
  })
}

// Saving an invoice also makes prices, so the ingredient screens must refresh too.
function useRefreshAll(venueId: string) {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['invoices', venueId] }),
      queryClient.invalidateQueries({ queryKey: ['ingredients', venueId] }),
    ])
}

export function useSaveInvoice(venueId: string) {
  const refresh = useRefreshAll(venueId)
  return useMutation({
    mutationFn: async (body: InvoiceToSave) => {
      const { data, error } = await call(() =>
        api.POST('/api/venues/{venue_id}/invoices', {
          params: { path: { venue_id: venueId } },
          body,
        }),
      )
      return data ?? fail(error)
    },
    onSuccess: refresh,
  })
}

export function useDeleteInvoice(venueId: string, id: string) {
  const refresh = useRefreshAll(venueId)
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const { error, response } = await call(() =>
        api.DELETE('/api/venues/{venue_id}/invoices/{invoice_id}', {
          params: { path: { venue_id: venueId, invoice_id: id } },
        }),
      )
      if (!response.ok) fail(error)
    },
    // Refresh the list and the ingredients, but NOT this invoice's own page query: the API now
    // answers 404 for it, and the page would flash "not found" before it moves on to the list.
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: listKey(venueId) }),
        queryClient.invalidateQueries({ queryKey: ['ingredients', venueId] }),
      ]),
    onError: refresh, // "not found" means it is gone already: show the truth
  })
}
