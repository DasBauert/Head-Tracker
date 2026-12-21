import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import createClient, { type Client } from 'openapi-fetch'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

import type { components, paths } from './api-types'
import { useBackend } from './backend'
import { EventsProvider } from './events'

export type Schemas = components['schemas']
export type DualSettings = Schemas['DualSettings']
export type SingleSettings = Schemas['SingleSettings']
export type CameraConfig = Schemas['CameraConfig']
export type CameraRef = Schemas['CameraRef']
export type ApiClient = Client<paths>

/** Error of an API response. For 422 fieldErrors contains the messages per field path. */
// eslint-disable-next-line react-refresh/only-export-components
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: unknown
  ) {
    super(typeof detail === 'string' ? detail : `Request failed (${status})`)
  }

  /** {"camera_b.device": "...", "udp_port": "..."} from FastAPI/pydantic 422 responses */
  get fieldErrors(): Record<string, string> {
    if (this.status !== 422 || !Array.isArray(this.detail)) return {}
    const out: Record<string, string> = {}
    for (const e of this.detail as { loc?: (string | number)[]; msg?: string }[]) {
      const path = (e.loc ?? []).filter((p) => p !== 'body').join('.')
      out[path] = (e.msg ?? 'invalid').replace(/^Value error, /, '')
    }
    return out
  }
}

/** Unwrap an openapi-fetch result: return the data or throw an ApiError. */
// eslint-disable-next-line react-refresh/only-export-components
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    const detail = (result.error as { detail?: unknown } | undefined)?.detail ?? result.error
    throw new ApiError(result.response.status, detail)
  }
  return result.data as T
}

const ApiContext = createContext<ApiClient | null>(null)

/**
 * Provides the client, query cache and event stream. Only use below the
 * BackendGate - there the backend URL is guaranteed to be known.
 */
export function ApiProvider({ children }: { children: React.ReactNode }): React.JSX.Element {
  const { url } = useBackend()
  const client = useMemo(() => (url ? createClient<paths>({ baseUrl: url }) : null), [url])
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 5_000 }
        }
      })
  )
  // new backend (restart = new port): discard old responses
  useEffect(() => {
    queryClient.resetQueries()
  }, [url, queryClient])

  return (
    <ApiContext.Provider value={client}>
      <QueryClientProvider client={queryClient}>
        <EventsProvider url={url}>{children}</EventsProvider>
      </QueryClientProvider>
    </ApiContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useApi(): ApiClient {
  const client = useContext(ApiContext)
  if (!client) throw new Error('useApi() used before the backend URL is known')
  return client
}
