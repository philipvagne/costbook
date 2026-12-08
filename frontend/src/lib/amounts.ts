// Helpers for typed amounts. They only give HINTS and tidy the text before it is sent.
// The API is the one judge of whether an amount is valid, and nothing here does any maths.

// A space inside a number ("1 250") is a common slip, so it gets its own specific hint.
export function hasSpaceInside(text: string): boolean {
  return /\s/.test(text.trim())
}

// While typing, "5," is just a number that is not finished yet, so it is not an error. When
// sending, the lonely separator at the end is dropped: "5," and "5." are sent as "5".
export function tidyAmount(text: string): string {
  return text.trim().replace(/[.,]$/, '')
}
