import { Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { CameraView, type ImagePoint } from '@renderer/components/camera/CameraView'
import { Button } from '@renderer/components/ui/button'
import { TrackOverlay, type DualTrackResult } from '../dual/tracking/TrackOverlay'
import { LedOverlay, type LedResult } from '../single/LedOverlay'
import type { Variant } from '@renderer/nav'
import type { CaptureSource, ScreenCapture } from './useScreenCapture'

/**
 * The camera images while measuring: tracking overlays (marker / LEDs) in
 * marker mode, click picking in both images in click mode.
 */
export function CaptureCameras({
  variant,
  capture,
  source,
  onPick
}: {
  variant: Variant
  capture: ScreenCapture
  source: CaptureSource
  onPick: (role: string, p: ImagePoint) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const { session } = capture
  const roles = variant === 'dual' ? (['a', 'b'] as const) : (['0'] as const)

  if (capture.blockedBy)
    return (
      <div className="flex items-center justify-between gap-3 rounded-lg border bg-card px-4 py-3 text-sm">
        <span className="text-muted-foreground">
          {t('screens.camerasBusy', { label: capture.blockedBy.label })}
        </span>
        <Button size="sm" variant="outline" onClick={capture.takeOver}>
          {t('screens.camerasTakeOver')}
        </Button>
      </div>
    )

  return (
    <div className={`grid gap-3 ${roles.length > 1 ? 'grid-cols-2' : 'grid-cols-1'}`}>
      {roles.map((role) => {
        const mode = session?.modes[role]
        if (!session || !mode)
          return (
            <div
              key={role}
              className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card"
            >
              <Loader2 className="size-5 animate-spin text-muted-foreground" />
            </div>
          )
        const clicking = source === 'click' && !capture.measuring
        const c = capture.clicks[role]
        const s = mode.width / 320
        return (
          <CameraView
            key={role}
            role={role}
            width={mode.width}
            height={mode.height}
            sessionKey={session.started_at}
            maxHeight="34vh"
            label={
              variant === 'dual'
                ? t('tracking.camera', { role: role.toUpperCase() })
                : t('singleTracking.camera')
            }
            cursor={source === 'click' ? (capture.measuring ? 'progress' : 'crosshair') : undefined}
            onImagePick={clicking ? (p) => onPick(role, p) : undefined}
          >
            {capture.tracking && variant === 'dual' && (
              <TrackOverlay
                role={role as 'a' | 'b'}
                width={mode.width}
                height={mode.height}
                result={capture.result as DualTrackResult | null}
              />
            )}
            {capture.tracking && variant === 'single' && (
              <LedOverlay
                width={mode.width}
                height={mode.height}
                result={capture.result as LedResult | null}
              />
            )}
            {c && (
              <circle
                cx={c.x}
                cy={c.y}
                r={s * 5}
                fill="none"
                stroke="#22d3ee"
                strokeWidth={s * 1.5}
              />
            )}
          </CameraView>
        )
      })}
    </div>
  )
}
