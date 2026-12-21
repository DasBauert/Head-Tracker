import type { Schemas } from '@renderer/lib/api'
import type { AdaptiveHsvStatus } from './AdaptiveHsvTest'

type Blob = number[] | null | undefined
type Point = number[] | null | undefined

export interface DualTrackResult {
  adaptive_hsv?: Record<string, AdaptiveHsvStatus> | null
  blob_a?: Blob
  blob_b?: Blob
  blob2_a?: Blob
  blob2_b?: Blob
  marker?: number[] | null
  marker_filtered?: number[] | null
  marker2?: number[] | null
  marker2_filtered?: number[] | null
  eye?: number[] | null
  eye_method?: 'two_markers' | 'held' | 'target' | null
  eye_px?: Record<string, Point> | null
  yaw_deg?: number | null
  head_forward?: number[] | null
  head_up?: number[] | null
  send?: number[] | null
  rejected?: boolean
  jump_cm?: number | null
  /** marker A seen in both cameras, but the blobs cannot be the same point */
  mismatch?: boolean
  pair_error_px?: number | null
  pair_error2_px?: number | null
  marker_distance_cm?: number | null
  /** marker B found but not used (wrong distance to A, or no fitting pair) */
  marker2_ignored?: boolean
}

const COLORS = { markerA: '#ef4444', markerB: '#3b82f6', eye: '#22c55e', zone: '#9ca3af' }

/**
 * Overlay of a camera image (image pixels): exclusion zones (grey, dashed),
 * marker A (red), marker B (blue), back-projected eye position (green). A marker
 * whose blobs were found but not used (no fitting pair, wrong distance) is dashed.
 */
export function TrackOverlay({
  role,
  width,
  height,
  result,
  zones
}: {
  role: 'a' | 'b'
  width: number
  height: number
  result: DualTrackResult | null
  zones?: Schemas['ZoneSet']
}): React.JSX.Element {
  const r = Math.max(width, height) / 70
  const stroke = Math.max(width, height) / 320
  // zones may have been drawn at another resolution -> scale like the backend
  const sx = zones?.size ? width / zones.size[0] : 1
  const sy = zones?.size ? height / zones.size[1] : 1
  const blob = role === 'a' ? result?.blob_a : result?.blob_b
  const blob2 = role === 'a' ? result?.blob2_a : result?.blob2_b
  const eye = result?.eye_px?.[role]
  const dashed = `${stroke * 3} ${stroke * 2}`

  return (
    <>
      {zones?.rects.map(([x1, y1, x2, y2], i) => (
        <rect
          key={i}
          x={Math.min(x1, x2) * sx}
          y={Math.min(y1, y2) * sy}
          width={Math.abs(x2 - x1) * sx}
          height={Math.abs(y2 - y1) * sy}
          fill={COLORS.zone}
          fillOpacity={0.12}
          stroke={COLORS.zone}
          strokeWidth={stroke}
          strokeDasharray={`${stroke * 4} ${stroke * 3}`}
        />
      ))}
      {blob && (
        <circle
          cx={blob[0]}
          cy={blob[1]}
          r={r}
          fill="none"
          stroke={COLORS.markerA}
          strokeWidth={stroke * 2}
          strokeDasharray={result?.mismatch ? dashed : undefined}
        />
      )}
      {blob2 && (
        <circle
          cx={blob2[0]}
          cy={blob2[1]}
          r={r * 0.8}
          fill="none"
          stroke={COLORS.markerB}
          strokeWidth={stroke * 2}
          strokeDasharray={result?.marker2_ignored ? dashed : undefined}
        />
      )}
      {eye && (
        <g stroke={COLORS.eye} strokeWidth={stroke * 2}>
          <circle cx={eye[0]} cy={eye[1]} r={r * 0.7} fill="none" />
          <line x1={eye[0] - r * 1.2} y1={eye[1]} x2={eye[0] + r * 1.2} y2={eye[1]} />
          <line x1={eye[0]} y1={eye[1] - r * 1.2} x2={eye[0]} y2={eye[1] + r * 1.2} />
        </g>
      )}
    </>
  )
}
