import { createContext, useContext, useEffect, useState } from 'react'

import type { BackendStatus } from '../../../shared/backend'

export type { BackendStatus }

const INITIAL: BackendStatus = {
  phase: 'starting',
  url: null,
  attached: false,
  fakeCameras: false,
  error: null,
  log: []
}

const BackendContext = createContext<BackendStatus>(INITIAL)

/** One IPC subscription for the whole app - the status comes from the main process (main/backend.ts). */
export function BackendProvider({ children }: { children: React.ReactNode }): React.JSX.Element {
  const [status, setStatus] = useState<BackendStatus>(INITIAL)
  useEffect(() => {
    let alive = true
    // subscribe first, then fetch the current state - so no change in between gets lost
    const unsubscribe = window.api.backend.onStatus((s) => alive && setStatus(s))
    window.api.backend.getStatus().then((s) => alive && setStatus(s))
    return () => {
      alive = false
      unsubscribe()
    }
  }, [])
  return <BackendContext.Provider value={status}>{children}</BackendContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useBackend(): BackendStatus {
  return useContext(BackendContext)
}

// eslint-disable-next-line react-refresh/only-export-components
export function restartBackend(): Promise<void> {
  return window.api.backend.restart()
}
