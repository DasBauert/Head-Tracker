import { useTelemetry } from './telemetry'

type Blob = number[] | null
export type Detections = Record<string, { a: Blob; b: Blob }>

interface PreviewTelemetry {
  detections: Detections | null
}

interface TrackTelemetry {
  result: {
    blob_a?: Blob
    blob_b?: Blob
    blob2_a?: Blob
    blob2_b?: Blob
  }
}

/**
 * Where are markers A/B currently detected per camera? From the preview (own
 * detection, ~10x/s) or - while tracking - from the tracking.
 */
export function useDetections(): Detections | null {
  const preview = useTelemetry<PreviewTelemetry>('preview')
  const track = useTelemetry<TrackTelemetry>('track')
  if (preview?.detections) return preview.detections
  const r = track?.result
  if (!r) return null
  return {
    a: { a: r.blob_a ?? null, b: r.blob2_a ?? null },
    b: { a: r.blob_b ?? null, b: r.blob2_b ?? null }
  }
}
