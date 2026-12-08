// The API answers every error with {"detail": {"code": "..."}}. We keep only the code and turn
// it into a sentence for the person with i18n (errors.<code> in sv.json and en.json).
export class ApiError extends Error {
  code: string
  problems: Problem[] // only "invalid_invoice" carries these: what is wrong, and where

  constructor(code: string, problems: Problem[] = []) {
    super(code)
    this.code = code
    this.problems = problems
  }
}

// One thing wrong in an invoice draft: line (null = the header), the field and a code.
export type Problem = { line: number | null; field: string; code: string }

export function problemsFromError(error: unknown): Problem[] {
  const list = (error as { detail?: { problems?: unknown } } | undefined)?.detail?.problems
  return Array.isArray(list) ? (list as Problem[]) : []
}

// "network" means the request never got an answer (server down, no internet).
export function codeFromError(error: unknown): string {
  const detail = (error as { detail?: { code?: unknown } } | undefined)?.detail
  return typeof detail?.code === 'string' ? detail.code : 'unknown'
}
