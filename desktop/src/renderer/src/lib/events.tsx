import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'

import type { Variant } from '@renderer/nav'
import { calibrationKeys, queryKeys } from './queryKeys'

/** Messages from the backend via /ws/events (see backend/ps3eye/api/routers/events.py). */
export type ServerEvent =
  | { type: 'hello' }
  | { type: 'settings'; variant: Variant }
  | { type: 'screens'; variant: Variant }
  | { type: 'session'; session: unknown }
  | { type: string; [key: string]: unknown }

type Listener = (event: ServerEvent) => void

interface EventsContextValue {
  connected: boolean
  subscribe: (listener: Listener) => () => void
}

const EventsContext = createContext<EventsContextValue>({
  connected: false,
  subscribe: () => () => {}
})

/**
 * Keeps a WebSocket connection to the backend (with reconnect) and distributes
 * the events. Settings changes invalidate the query cache directly so all open
 * views show the new state.
 */
export function EventsProvider({
  url,
  children
}: {
  url: string | null
  children: React.ReactNode
}): React.JSX.Element {
  const queryClient = useQueryClient()
  const listeners = useRef(new Set<Listener>())
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    if (!url) return
    let ws: WebSocket | null = null
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let attempt = 0
    let closed = false

    const connect = (): void => {
      ws = new WebSocket(`${url.replace(/^http/, 'ws')}/ws/events`)
      ws.onopen = () => {
        attempt = 0
        setConnected(true)
      }
      ws.onmessage = (msg) => {
        const event = JSON.parse(msg.data as string) as ServerEvent
        if (event.type === 'settings') {
          void queryClient.invalidateQueries({
            queryKey: queryKeys.settings(event.variant as Variant)
          })
          // origin/calibration can change the geometry, the camera choice the calibration status
          void queryClient.invalidateQueries({ queryKey: queryKeys.geometry })
          void queryClient.invalidateQueries({ queryKey: calibrationKeys.status })
        } else if (event.type === 'screens') {
          void queryClient.invalidateQueries({
            queryKey: queryKeys.screens(event.variant as Variant)
          })
        } else if (event.type === 'setup') {
          // setup switched/created/copied into: settings, calibration, status - reload everything
          void queryClient.invalidateQueries()
        } else if (event.type === 'calibration') {
          // intrinsics copied from another setup / saved calibration activated
          for (const key of [
            calibrationKeys.status,
            calibrationKeys.library,
            queryKeys.geometry,
            queryKeys.screensAll
          ])
            void queryClient.invalidateQueries({ queryKey: key })
        } else if (event.type === 'session') {
          queryClient.setQueryData(queryKeys.session, event.session ?? null)
        }
        // almost every event can change the setup progress (settings, calibration,
        // camera choice, session end after apply) - cheap to query again
        if (['settings', 'calibration', 'setup', 'session'].includes(event.type))
          void queryClient.invalidateQueries({ queryKey: queryKeys.setupStatusAll })
        for (const listener of listeners.current) listener(event)
      }
      ws.onclose = () => {
        setConnected(false)
        if (closed) return
        // 0.5 s, 1 s, 2 s, ... max 5 s - the backend may be restarting
        retryTimer = setTimeout(connect, Math.min(5000, 500 * 2 ** attempt++))
      }
    }
    connect()

    return () => {
      closed = true
      clearTimeout(retryTimer)
      ws?.close()
    }
  }, [url, queryClient])

  const subscribe = useCallback((listener: Listener) => {
    listeners.current.add(listener)
    return () => {
      listeners.current.delete(listener)
    }
  }, [])
  const value = useMemo(() => ({ connected, subscribe }), [connected, subscribe])

  return <EventsContext.Provider value={value}>{children}</EventsContext.Provider>
}

/** Calls listener for every event of the given type. */
// eslint-disable-next-line react-refresh/only-export-components
export function useServerEvent(type: string, listener: Listener): void {
  const { subscribe } = useContext(EventsContext)
  const latest = useRef(listener)
  useEffect(() => {
    latest.current = listener
  })
  useEffect(() => subscribe((e) => e.type === type && latest.current(e)), [subscribe, type])
}

// eslint-disable-next-line react-refresh/only-export-components
export function useEventsConnected(): boolean {
  return useContext(EventsContext).connected
}
