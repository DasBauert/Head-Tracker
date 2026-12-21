import type { Variant } from '@renderer/nav'
import type { CameraRef } from './api'

/** Central query keys - also for targeted invalidation by backend events. */
export const queryKeys = {
  health: ['health'] as const,
  cameras: ['cameras'] as const,
  cameraModes: (ref: Pick<CameraRef, 'backend' | 'id' | 'path'>) =>
    ['camera-modes', ref.backend, ref.id, ref.path ?? null] as const,
  settings: (variant: Variant) => ['settings', variant] as const,
  settingsSchema: (variant: Variant) => ['settings-schema', variant] as const,
  session: ['session'] as const,
  geometry: ['geometry'] as const,
  /** setup progress (overview, checks in the sidebar, tracking lock) */
  setupStatus: (variant: Variant) => ['setup-status', variant] as const,
  setupStatusAll: ['setup-status'] as const,
  setups: (variant: Variant) => ['setups', variant] as const,
  logFiles: (variant: Variant) => ['log-files', variant] as const,
  logAnalysis: (variant: Variant, path: string | null) => ['log-analysis', variant, path] as const,
  screens: (variant: Variant) => ['screens', variant] as const,
  screensAll: ['screens'] as const,
  unity: (variant: Variant) => ['unity', variant] as const
}

export const calibrationKeys = {
  status: ['calibration-status'] as const,
  library: ['camera-library'] as const
}
