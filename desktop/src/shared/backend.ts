/** Types for the Python backend shared between main process, preload and renderer. */

export type BackendPhase = 'starting' | 'ready' | 'failed' | 'stopped'

export interface BackendStatus {
  phase: BackendPhase
  /** Base URL once known, e.g. http://127.0.0.1:53712 */
  url: string | null
  /** true = no own process, attached via PS3EYE_BACKEND_URL */
  attached: boolean
  fakeCameras: boolean
  error: string | null
  /** last output lines of the backend - for the error display */
  log: string[]
}

export const BACKEND_IPC = {
  getStatus: 'backend:get-status',
  restart: 'backend:restart',
  status: 'backend:status'
} as const
