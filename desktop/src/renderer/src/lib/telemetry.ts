import { useEffect, useRef, useState } from 'react'

import { useServerEvent, type ServerEvent } from './events'

/**
 * Newest telemetry of a session kind. The backend sends up to 30x/s - the state
 * is updated at most once per screen frame.
 */
export function useTelemetry<T extends object>(kind: string): (T & ServerEvent) | null {
  const [value, setValue] = useState<(T & ServerEvent) | null>(null)
  const pending = useRef<(T & ServerEvent) | null>(null)
  const frame = useRef<number | null>(null)

  useServerEvent('telemetry', (event) => {
    if ((event as { kind?: unknown }).kind !== kind) return
    pending.current = event as T & ServerEvent
    if (frame.current === null) {
      frame.current = requestAnimationFrame(() => {
        frame.current = null
        setValue(pending.current)
      })
    }
  })

  useEffect(
    () => () => {
      if (frame.current !== null) cancelAnimationFrame(frame.current)
    },
    []
  )
  return value
}
