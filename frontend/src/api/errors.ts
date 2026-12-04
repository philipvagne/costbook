// The API answers every error with {"detail": {"code": "..."}}. We keep only the code and turn
// it into a sentence for the person with i18n (errors.<code> in sv.json and en.json).
export class ApiError extends Error {
  code: string

  constructor(code: string) {
    super(code)
    this.code = code
  }
}

// "network" means the request never got an answer (server down, no internet).
export function codeFromError(error: unknown): string {
  const detail = (error as { detail?: { code?: unknown } } | undefined)?.detail
  return typeof detail?.code === 'string' ? detail.code : 'unknown'
}
