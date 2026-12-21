import { useState } from 'react'
import { Crosshair, Loader2, MousePointerClick, Play, Square } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Button } from '@renderer/components/ui/button'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import { useTrackingBlockers } from '@renderer/lib/useTrackingBlockers'
import type { Variant } from '@renderer/nav'
import { fmtVec, type Vec3 } from './layout'
import type { CaptureSource, ScreenCapture } from './useScreenCapture'

/**
 * Measuring a point, under the camera images: the tracked marker held still at a
 * screen corner (averaged), or the corner clicked in both camera images (dual).
 */
export function CapturePanel({
  variant,
  capture,
  source,
  onSourceChange,
  canClick,
  onAdd,
  onHighlight
}: {
  variant: Variant
  capture: ScreenCapture
  source: CaptureSource
  onSourceChange: (s: CaptureSource) => void
  /** click mode needs the stereo calibration */
  canClick: boolean
  /** add a measured point, returns its id */
  onAdd: (position: Vec3) => string
  onHighlight: (id: string | null) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const blockers = useTrackingBlockers(variant)
  const [lastSpread, setLastSpread] = useState<number | null>(null)

  const captureMarker = async (): Promise<void> => {
    const result = await capture.capture()
    if (!result) {
      toast.error(t('screens.captureFailed'))
      return
    }
    const rounded = result.position.map((x) => Math.round(x * 10) / 10) as Vec3
    const id = onAdd(rounded)
    onHighlight(id)
    setLastSpread(result.spreadCm)
    if (result.spreadCm > 1)
      toast.warning(t('screens.captureShaky', { cm: result.spreadCm.toFixed(1) }))
  }

  return (
    <div className="flex flex-col gap-2 rounded-md border bg-background/50 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium">{t('screens.captureTitle')}</span>
        {variant === 'dual' && (
          <Segmented
            value={source}
            onChange={onSourceChange}
            options={[
              { value: 'marker', label: t('screens.sourceMarker') },
              { value: 'click', label: t('screens.sourceClick') }
            ]}
          />
        )}
      </div>
      {source === 'click' && !canClick ? (
        <p className="text-xs text-warning">{t('measure.needsCalibration')}</p>
      ) : source === 'click' ? (
        <p className="flex items-center gap-2 text-xs text-primary">
          <MousePointerClick className="size-4 shrink-0" />
          {capture.measuring
            ? t('screens.clickMeasuring')
            : capture.clicks.a
              ? t('screens.clickB')
              : capture.clicks.b
                ? t('screens.clickA')
                : t('screens.clickStart')}
        </p>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">
            {variant === 'dual' ? t('screens.captureHint') : t('screens.captureHintSingle')}
          </p>
          {!capture.tracking && blockers.notice}
          <div className="flex items-center gap-2">
            {capture.tracking ? (
              <>
                <Button
                  size="sm"
                  onClick={() => void captureMarker()}
                  disabled={capture.capturing || !capture.live}
                >
                  {capture.capturing ? <Loader2 className="animate-spin" /> : <Crosshair />}
                  {capture.capturing ? t('screens.capturing') : t('screens.capture')}
                </Button>
                <Button size="sm" variant="ghost" onClick={capture.stopTracking}>
                  <Square />
                  {t('tracking.stop')}
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                variant="outline"
                onClick={capture.startTracking}
                disabled={capture.starting || blockers.blocked}
              >
                {capture.starting ? <Loader2 className="animate-spin" /> : <Play />}
                {t('screens.startTracking')}
              </Button>
            )}
            <span className="ml-auto font-mono text-xs text-muted-foreground">
              {capture.tracking
                ? capture.live
                  ? fmtVec(capture.live)
                  : t('screens.notDetected')
                : ''}
            </span>
          </div>
          {lastSpread !== null && (
            <span className="text-[11px] text-muted-foreground">
              {t('screens.lastSpread', { cm: lastSpread.toFixed(2) })}
            </span>
          )}
        </>
      )}
    </div>
  )
}
