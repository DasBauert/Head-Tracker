/**
 * TanStack Query hooks for all backend endpoints. Components only use these
 * hooks, never fetch directly - caching, loading state and invalidation (e.g.
 * through events from the backend) are handled in one place this way.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult
} from '@tanstack/react-query'

import type { Variant } from '@renderer/nav'
import { useApi, unwrap, type ApiError, type CameraRef, type Schemas } from './api'
import { calibrationKeys, queryKeys } from './queryKeys'

export { queryKeys }

export type SettingsOf<V extends Variant> = V extends 'dual'
  ? Schemas['DualSettings']
  : Schemas['SingleSettings']

/** JSON schema of the settings (pydantic) - basis of the generated form. */
export type SettingsSchema = Record<string, unknown>

export function useHealth(): UseQueryResult<Schemas['Health']> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: async () => unwrap(await api.GET('/api/health')),
    refetchInterval: 5_000
  })
}

export function useCameras(): UseQueryResult<Schemas['CameraList']> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.cameras,
    queryFn: async () => unwrap(await api.GET('/api/cameras')),
    staleTime: 30_000
  })
}

export function useCameraModes(
  ref: Pick<CameraRef, 'backend' | 'id' | 'path'> | null
): UseQueryResult<Schemas['CameraModes']> {
  const api = useApi()
  return useQuery({
    queryKey: ref ? queryKeys.cameraModes(ref) : ['camera-modes', 'none'],
    enabled: ref !== null,
    // modes do not change as long as the same device is meant (the query can take seconds)
    staleTime: Infinity,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/cameras/modes', {
          params: { query: { backend: ref!.backend, id: ref!.id, path: ref!.path ?? undefined } }
        })
      )
  })
}

export function useSettings<V extends Variant>(variant: V): UseQueryResult<SettingsOf<V>> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.settings(variant),
    queryFn: async () =>
      (variant === 'dual'
        ? unwrap(await api.GET('/api/dual/settings'))
        : unwrap(await api.GET('/api/single/settings'))) as SettingsOf<V>
  })
}

export function useSettingsSchema(variant: Variant): UseQueryResult<SettingsSchema> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.settingsSchema(variant),
    staleTime: Infinity, // only changes with the backend code
    queryFn: async () =>
      (variant === 'dual'
        ? unwrap(await api.GET('/api/dual/settings/schema'))
        : unwrap(await api.GET('/api/single/settings/schema'))) as SettingsSchema
  })
}

/** PATCH: only send the changed fields; the response replaces the cache directly. */
export function useUpdateSettings<V extends Variant>(
  variant: V
): UseMutationResult<SettingsOf<V>, ApiError, Partial<SettingsOf<V>>> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (changes) => {
      const body = changes as Record<string, unknown>
      return (
        variant === 'dual'
          ? unwrap(await api.PATCH('/api/dual/settings', { body }))
          : unwrap(await api.PATCH('/api/single/settings', { body }))
      ) as SettingsOf<V>
    },
    onSuccess: (data) => queryClient.setQueryData(queryKeys.settings(variant), data)
  })
}

export function useResetSettings<V extends Variant>(
  variant: V
): UseMutationResult<SettingsOf<V>, ApiError, void> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () =>
      (variant === 'dual'
        ? unwrap(await api.POST('/api/dual/settings/reset'))
        : unwrap(await api.POST('/api/single/settings/reset'))) as SettingsOf<V>,
    onSuccess: (data) => queryClient.setQueryData(queryKeys.settings(variant), data)
  })
}

// --- Sessions -------------------------------------------------------------------

export type SessionStatus = Schemas['SessionStatus']

export function useSession(): UseQueryResult<SessionStatus | null> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.session,
    // changes arrive via events (see events.tsx) - polling only as a fallback
    refetchInterval: 5_000,
    queryFn: async () => unwrap(await api.GET('/api/session')) ?? null
  })
}

export interface StartSessionArgs {
  variant: Variant
  kind: string
  params?: Record<string, unknown>
  /** Replace a running other session (otherwise 409 -> ApiError with detail.current) */
  replace?: boolean
}

export function useStartSession(): UseMutationResult<SessionStatus, ApiError, StartSessionArgs> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ variant, kind, params = {}, replace = false }) =>
      unwrap(await api.POST('/api/session', { body: { variant, kind, params, replace } })),
    // Do not cache the response: the "running" event can arrive before it and
    // would otherwise be overwritten by the older "starting" - query fresh
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.session })
  })
}

export function useStopSession(): UseMutationResult<void, ApiError, void> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      unwrap(await api.DELETE('/api/session'))
    },
    onSuccess: () => queryClient.setQueryData(queryKeys.session, null)
  })
}

export function useGeometry(enabled = true): UseQueryResult<Schemas['Geometry'], ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.geometry,
    enabled,
    retry: false, // 404 = not calibrated yet
    queryFn: async () => unwrap(await api.GET('/api/dual/geometry'))
  })
}

export function useSwapCameras(): UseMutationResult<Schemas['DualSettings'], ApiError, void> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/dual/swap-cameras')) as Schemas['DualSettings'],
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.settings('dual'), data)
      void queryClient.invalidateQueries({ queryKey: queryKeys.geometry })
      void queryClient.invalidateQueries({ queryKey: queryKeys.screensAll }) // points converted
    }
  })
}

// --- calibration (dual) ------------------------------------------------------------

export type CalibrationStatus = Schemas['CalibrationStatus']

export function useCalibrationStatus(): UseQueryResult<CalibrationStatus, ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: calibrationKeys.status,
    queryFn: async () => unwrap(await api.GET('/api/dual/calibration/status'))
  })
}

/** Command to the running session (e.g. calibration: capture/compute/apply). */
export function useSessionAction(): UseMutationResult<
  Record<string, unknown>,
  ApiError,
  { action: string; payload?: Record<string, unknown> }
> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ action, payload = {} }) =>
      unwrap(await api.POST('/api/session/action', { body: { action, payload } })),
    onSuccess: (_data, { action }) => {
      if (action === 'apply') {
        void queryClient.invalidateQueries({ queryKey: queryKeys.setupStatusAll })
        for (const key of [calibrationKeys.status, calibrationKeys.library])
          void queryClient.invalidateQueries({ queryKey: key })
        void queryClient.invalidateQueries({ queryKey: queryKeys.geometry })
        // new extrinsics convert the measured screen points (backend)
        void queryClient.invalidateQueries({ queryKey: queryKeys.screensAll })
      }
    }
  })
}

// --- Setups ----------------------------------------------------------------------------

export type SetupList = Schemas['SetupList']
export type SetupInfo = Schemas['SetupInfo']
export type LibraryCamera = Schemas['LibraryCamera']

export function useSetups(variant: Variant): UseQueryResult<SetupList, ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.setups(variant),
    queryFn: async () =>
      unwrap(await api.GET('/api/{variant}/setups', { params: { path: { variant } } }))
  })
}

/**
 * Setup actions change practically everything (settings, calibration, status) -
 * afterwards reload the whole cache instead of juggling single keys.
 */
function useSetupMutation<A>(
  run: (args: A) => Promise<SetupList>
): UseMutationResult<SetupList, ApiError, A> {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: () => queryClient.invalidateQueries()
  })
}

export function useCreateSetup(
  variant: Variant
): UseMutationResult<SetupList, ApiError, { name: string; copy_from?: string | null }> {
  const api = useApi()
  return useSetupMutation(async (body) =>
    unwrap(await api.POST('/api/{variant}/setups', { params: { path: { variant } }, body }))
  )
}

export function useActivateSetup(variant: Variant): UseMutationResult<SetupList, ApiError, string> {
  const api = useApi()
  return useSetupMutation(async (id) =>
    unwrap(
      await api.POST('/api/{variant}/setups/{setup_id}/activate', {
        params: { path: { variant, setup_id: id } }
      })
    )
  )
}

export function useRenameSetup(
  variant: Variant
): UseMutationResult<SetupList, ApiError, { id: string; name: string }> {
  const api = useApi()
  return useSetupMutation(async ({ id, name }) =>
    unwrap(
      await api.PATCH('/api/{variant}/setups/{setup_id}', {
        params: { path: { variant, setup_id: id } },
        body: { name }
      })
    )
  )
}

export function useDeleteSetup(variant: Variant): UseMutationResult<SetupList, ApiError, string> {
  const api = useApi()
  return useSetupMutation(async (id) =>
    unwrap(
      await api.DELETE('/api/{variant}/setups/{setup_id}', {
        params: { path: { variant, setup_id: id } }
      })
    )
  )
}

export function useImportSections(
  variant: Variant
): UseMutationResult<SetupList, ApiError, { source: string; sections: string[] }> {
  const api = useApi()
  return useSetupMutation(async (body) =>
    unwrap(await api.POST('/api/{variant}/setups/import', { params: { path: { variant } }, body }))
  )
}

export function useCameraLibrary(): UseQueryResult<LibraryCamera[], ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: calibrationKeys.library,
    queryFn: async () => unwrap(await api.GET('/api/cameras/library'))
  })
}

// --- position logs ------------------------------------------------------------

export type LogFile = Schemas['LogFile']
export type LogReport = Schemas['LogReport']

/** Position logs of the variant (one per tracking run), newest first. */
export function useLogFiles(variant: Variant): UseQueryResult<LogFile[], ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.logFiles(variant),
    queryFn: async () =>
      unwrap(await api.GET('/api/{variant}/logs', { params: { path: { variant } } }))
  })
}

/** Analysis of a log file; path null = the newest log of the variant. */
export function useLogAnalysis(
  variant: Variant,
  path: string | null
): UseQueryResult<LogReport, ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.logAnalysis(variant, path),
    retry: false, // 404 = no log yet
    queryFn: async () =>
      unwrap(
        await api.GET('/api/{variant}/log-analysis', {
          params: { path: { variant }, query: { path: path ?? undefined } }
        })
      )
  })
}

// --- setup progress ---------------------------------------------------------

export type SetupStatus = Schemas['SetupStatus']
export type SetupStep = Schemas['SetupStep']

export function useSetupStatus(variant: Variant): UseQueryResult<SetupStatus, ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.setupStatus(variant),
    queryFn: async () =>
      unwrap(await api.GET('/api/{variant}/status', { params: { path: { variant } } }))
  })
}

export function useConfirmStep(variant: Variant): UseMutationResult<SetupStatus, ApiError, string> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (step) =>
      unwrap(
        await api.POST('/api/{variant}/setup/{step}/confirm', {
          params: { path: { variant, step } }
        })
      ),
    onSuccess: (data) => queryClient.setQueryData(queryKeys.setupStatus(variant), data)
  })
}

// --- screens and Unity ------------------------------------------------------------------

export type MeasureResult = Schemas['MeasureResult']

/** The same physical point clicked in both camera images -> world coordinates (dual). */
export function useMeasurePoint(): UseMutationResult<
  MeasureResult,
  ApiError,
  { a: [number, number]; b: [number, number] }
> {
  const api = useApi()
  return useMutation({
    mutationFn: async ({ a, b }) =>
      unwrap(await api.POST('/api/dual/measure', { body: { pt_a: a, pt_b: b } }))
  })
}

export type ScreensState = Schemas['ScreensState']
export type ScreenLayout = Schemas['ScreenLayout']
export type UnityStatus = Schemas['UnityStatus']

export function useScreens(variant: Variant): UseQueryResult<ScreensState, ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.screens(variant),
    queryFn: async () =>
      unwrap(await api.GET('/api/{variant}/screens', { params: { path: { variant } } }))
  })
}

/** Save the layout of the active setup; the answer (placed screens) goes into the cache. */
export function useSaveScreens(
  variant: Variant
): UseMutationResult<ScreensState, ApiError, ScreenLayout> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    // openapi-fetch widens the tuples of the answer to arrays; the backend sends exactly 3
    mutationFn: async (layout) =>
      unwrap(
        await api.PUT('/api/{variant}/screens', { params: { path: { variant } }, body: layout })
      ) as ScreensState,
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.screens(variant), data)
      void queryClient.invalidateQueries({ queryKey: queryKeys.unity(variant) })
    }
  })
}

export function useUnityStatus(variant: Variant): UseQueryResult<UnityStatus, ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.unity(variant),
    queryFn: async () =>
      unwrap(await api.GET('/api/{variant}/unity', { params: { path: { variant } } })),
    // while Unity builds the scene (or is open), keep the status current
    refetchInterval: (query) =>
      query.state.data?.build.state === 'running'
        ? 1000
        : query.state.data?.project_ok
          ? 5000
          : false
  })
}

export function useUnityExport(
  variant: Variant
): UseMutationResult<Schemas['ExportResult'], ApiError, { setup_scene: boolean }> {
  const api = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body) =>
      unwrap(
        await api.POST('/api/{variant}/unity/export', { params: { path: { variant } }, body })
      ),
    onSuccess: (data) => queryClient.setQueryData(queryKeys.unity(variant), data.status)
  })
}
