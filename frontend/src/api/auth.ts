import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { components } from './schema'
import { api, setCsrfToken } from './client'
import { ApiError, codeFromError } from './errors'
import { forgetEverythingExceptMe } from './queryClient'

export type Me = components['schemas']['Me']

// Runs a request and turns "could not reach the server" into the same ApiError as an API error.
async function call<T>(run: () => Promise<{ data?: T; error?: unknown; response: Response }>) {
  try {
    return await run()
  } catch {
    throw new ApiError('network')
  }
}

// Who is signed in? null means "nobody" (the API answers 401), which is normal, not an error.
async function fetchMe(): Promise<Me | null> {
  const { data, error, response } = await call(() => api.GET('/api/auth/me'))
  if (response.status === 401) {
    setCsrfToken(null)
    return null
  }
  if (!data) throw new ApiError(codeFromError(error))
  setCsrfToken(data.csrf_token)
  return data
}

export function useMe() {
  // retry: false because "not signed in" is an answer, and a real failure should show at once.
  // staleTime: an answer younger than 30 seconds is reused when a new page asks for it, instead
  // of being fetched again. We ask again explicitly when it matters (after login, logout and a
  // refused CSRF check).
  return useQuery({ queryKey: ['me'], queryFn: fetchMe, retry: false, staleTime: 30_000 })
}

export function useRequestLink() {
  return useMutation({
    mutationFn: async (email: string) => {
      const { error, response } = await call(() =>
        api.POST('/api/auth/email/request', { body: { email } }),
      )
      if (!response.ok) throw new ApiError(codeFromError(error))
    },
  })
}

export function useVerifyLink() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (token: string) => {
      const { data, error } = await call(() =>
        api.POST('/api/auth/email/verify', { body: { token } }),
      )
      if (!data) throw new ApiError(codeFromError(error))
      return data
    },
    onSuccess: (me) => {
      setCsrfToken(me.csrf_token)
      queryClient.setQueryData(['me'], me)
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const { error, response } = await call(() => api.POST('/api/auth/logout'))
      if (!response.ok) throw new ApiError(codeFromError(error))
    },
    onSuccess: () => {
      setCsrfToken(null)
      forgetEverythingExceptMe(queryClient)
      queryClient.setQueryData(['me'], null)
    },
    onError: (error) => {
      // The CSRF value was stale (for example the session changed in another tab). Ask who we
      // are now; the screen updates by itself, and we never silently retry.
      if (error instanceof ApiError && error.code === 'csrf_failed') {
        void queryClient.invalidateQueries({ queryKey: ['me'] })
      }
    },
  })
}
