import { useRef, useState } from 'react'

import type { ImagePoint } from '@renderer/components/camera/CameraView'
import { useServerEvent } from '@renderer/lib/events'
import {
  useMeasurePoint,
  useStartSession,
  type MeasureResult,
  type SessionStatus
} from '@renderer/lib/queries'
import { useTelemetry } from '@renderer/lib/telemetry'
import { usePreview } from '@renderer/lib/usePreview'
import { useSessionControl } from '@renderer/lib/useSessionControl'
import type { Variant } from '@renderer/nav'
import type { Vec3 } from './layout'

/**
 * How a point is measured: "marker" = the tracker's position averaged over
 * 1.5 s (dual: marker A, single: the rig's tracked point); "click" = the same
 * point clicked in both camera images, as in the measure tool (dual only).
 */
export type CaptureSource = 'marker' | 'click'

/** Telemetry of the track session (both variants) - what the overlays and captures use. */
export interface TrackResult {
  marker?: number[] | null
  send?: number[] | null
  [key: string]: unknown
}

export interface Capture {
  position: Vec3
  /** RMS distance of the samples from their mean (cm) - how still it was held */
  spreadCm: number
}

export interface ScreenCapture {
  /** the session whose camera images are shown (preview or tracking) */
  session: SessionStatus | null
  /** a session of the other variant holds the cameras */
  blockedBy: SessionStatus | null
  takeOver: () => void
  tracking: boolean
  starting: boolean
  startTracking: () => void
  stopTracking: () => void
  /** "replace the other session?" - render once in the page */
  dialog: React.JSX.Element
  result: TrackResult | null
  /** current tracked position (marker A / tracked point), null if not detected */
  live: number[] | null
  /** current head position sent to Unity */
  head: number[] | null
  capturing: boolean
  capture: () => Promise<Capture | null>
  /** click mode: the points clicked so far, per camera role */
  clicks: Record<string, ImagePoint>
  measuring: boolean
  /** click in one camera; with both clicked the point is triangulated */
  click: (role: string, p: ImagePoint) => Promise<MeasureResult | null>
}

const CAPTURE_MS = 1500
const MIN_SAMPLES = 10

const position = (r: TrackResult | null | undefined, variant: Variant): number[] | null =>
  (variant === 'dual' ? r?.marker : r?.send) ?? null

export function useScreenCapture(variant: Variant): ScreenCapture {
  const preview = usePreview(variant)
  const control = useSessionControl(variant, 'track')
  const start = useStartSession()
  const measure = useMeasurePoint()
  const tracking = control.session?.state === 'running'
  const telemetry = useTelemetry<{ result?: TrackResult }>('track')
  const result = tracking ? (telemetry?.result ?? null) : null
  const samples = useRef<number[][] | null>(null)
  const [capturing, setCapturing] = useState(false)
  const [clicks, setClicks] = useState<Record<string, ImagePoint>>({})

  useServerEvent('telemetry', (event) => {
    if ((event as { kind?: unknown }).kind !== 'track' || !samples.current) return
    const p = position((event as { result?: TrackResult }).result, variant)
    if (p && p.length === 3) samples.current.push(p)
  })

  const startTracking = (): void => {
    // our own preview is simply replaced; anything else is asked first
    if (preview.session?.kind === 'preview')
      start.mutate({ variant, kind: 'track', params: {}, replace: true })
    else control.start()
  }

  const capture = async (): Promise<Capture | null> => {
    samples.current = []
    setCapturing(true)
    await new Promise((resolve) => setTimeout(resolve, CAPTURE_MS))
    const got = samples.current ?? []
    samples.current = null
    setCapturing(false)
    if (got.length < MIN_SAMPLES) return null
    const mean = [0, 1, 2].map((i) => got.reduce((s, p) => s + p[i], 0) / got.length) as Vec3
    const spread = Math.sqrt(
      got.reduce(
        (s, p) => s + (p[0] - mean[0]) ** 2 + (p[1] - mean[1]) ** 2 + (p[2] - mean[2]) ** 2,
        0
      ) / got.length
    )
    return { position: mean, spreadCm: spread }
  }

  const click = async (role: string, p: ImagePoint): Promise<MeasureResult | null> => {
    const next = { ...clicks, [role]: p }
    setClicks(next)
    if (!next.a || !next.b) return null
    try {
      return await measure.mutateAsync({ a: [next.a.x, next.a.y], b: [next.b.x, next.b.y] })
    } catch (err) {
      return { position: null, depth_a_cm: 0, depth_b_cm: 0, error: (err as Error).message }
    } finally {
      setClicks({})
    }
  }

  return {
    session: preview.session,
    blockedBy: preview.blockedBy,
    takeOver: preview.takeOver,
    tracking,
    starting: start.isPending || control.starting,
    startTracking,
    stopTracking: control.stop,
    dialog: control.dialog,
    result,
    live: position(result, variant),
    head: result?.send ?? null,
    capturing,
    capture,
    clicks,
    measuring: measure.isPending,
    click
  }
}
