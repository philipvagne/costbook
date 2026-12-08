import { useMutation } from '@tanstack/react-query'
import { call } from './call'
import { api } from './client'
import { ApiError, codeFromError } from './errors'
import type { components } from './schema'

export type UploadAnswer = components['schemas']['UploadOut']
export type UploadedDraft = components['schemas']['DraftOut']
export type UploadedLine = components['schemas']['DraftLineOut']

// Sends the file as the request body itself (no form, so no file name is ever sent). The answer
// is a draft the review screen opens with, or the type of document when there is nothing to
// confirm (a credit note, an unreadable page). Nothing is kept in the browser.
export function useUploadInvoice(venueId: string) {
  return useMutation({
    mutationFn: async (file: File) => {
      const { data, error } = await call(() =>
        api.POST('/api/venues/{venue_id}/imports/invoices', {
          params: { path: { venue_id: venueId } },
          // The generated type says "text"; a File is sent as it is. Only its kind is told to
          // the API (which decides by the file's first bytes anyway).
          body: file as unknown as string,
          bodySerializer: (body) => body as BodyInit,
          headers: { 'Content-Type': file.type || 'application/octet-stream' } as never,
        }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
  })
}
