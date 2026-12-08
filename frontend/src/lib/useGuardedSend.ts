import { useRef, useState } from 'react'

// Sending something that changes data, safely:
// - never twice (the ref is set at once, before React has drawn the "busy" state; the mutation's
//   own isPending shows up a moment later, so two very fast clicks could both get through);
// - while it is on its way `busy` is true, and the form locks its fields, so nothing typed can
//   reset the request that is travelling.
// `send` runs the request. If it works, `whenDone` gets the answer. If it fails, nothing happens
// here: the error is in the mutation (create.error ...) and the form shows it by its field.
export function useGuardedSend() {
  const sending = useRef(false)
  const [busy, setBusy] = useState(false)

  async function send<T>(run: () => Promise<T>, whenDone: (answer: T) => void) {
    if (sending.current) return
    sending.current = true
    setBusy(true)
    try {
      whenDone(await run())
    } catch {
      // shown by the form, from the mutation's error
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  return { busy, send }
}
