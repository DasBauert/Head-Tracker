import { AlertTriangle, Loader2, Play, Square, XCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { CameraView } from '@renderer/components/camera/CameraView'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { StatTile } from '@renderer/components/stats/StatTile'
import { Button } from '@renderer/components/ui/button'
import { Scene3D } from '@renderer/components/scene/Scene3D'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { useScreens } from '@renderer/lib/queries'
import { useSessionControl } from '@renderer/lib/useSessionControl'
import { useTelemetry } from '@renderer/lib/telemetry'
import { useTrackingBlockers } from '@renderer/lib/useTrackingBlockers'
import { LedOverlay, type LedResult } from '../LedOverlay'

interface SingleTrackTelemetry {
  fps: Record<string, number>
  result: LedResult & {
    pose?: number[] | null
    send?: number[] | null
    yaw_deg?: number | null
    pitch_deg?: number | null
    roll_deg?: number | null
    error_px?: number | null
    rejected?: boolean
    jump_cm?: number | null
  }
  stats: {
    frames: number
    detection_rate: number
    rejected: number
    packets: number
    process_ms: number
  }
  udp: { ip: string; port: number; sent: number }
  warnings: string[]
}

const fmt = (v: number | null | undefined, digits = 1): string =>
  v === null || v === undefined ? '–' : v.toFixed(digits)

/** Tracking of the single-camera IR variant: three LEDs, position via UDP. */
export function SingleTrackingPage(): React.JSX.Element {
  const { t } = useTranslation()
  const control = useSessionControl('single', 'track')
  const { session } = control
  const telemetry = useTelemetry<SingleTrackTelemetry>('track')
  const running = session?.state === 'running'
  const live = running ? telemetry : null
  const result = live?.result ?? null
  const { blocked, notice } = useTrackingBlockers('single')
  const warnings = [...new Set([...(session?.warnings ?? []), ...(live?.warnings ?? [])])]
  const mode = session?.modes['0']
  const position = result?.send
  const nLeds = result?.points?.length ?? 0
  const screens = useScreens('single').data
  const hasScreens = (screens?.screens ?? []).some((s) => s.ok)

  const startStop =
    session && session.state !== 'error' ? (
      <Button variant="outline" onClick={control.stop}>
        <Square />
        {t('tracking.stop')}
      </Button>
    ) : (
      <Button onClick={control.start} disabled={control.starting || blocked}>
        {control.starting ? <Loader2 className="animate-spin" /> : <Play />}
        {t('tracking.start')}
      </Button>
    )

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      {control.dialog}
      <PageHeader
        title={t('pages.tracking.title')}
        description={t('singleTracking.description')}
        actions={startStop}
      />

      {!session && notice}
      {session?.state === 'error' && (
        <Notice tone="bad" icon={XCircle}>
          {session.error}
        </Notice>
      )}
      {warnings.map((w) => (
        <Notice key={w} tone="warn" icon={AlertTriangle}>
          {w}
        </Notice>
      ))}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
        {session && session.state !== 'error' ? (
          mode ? (
            <CameraView
              role="0"
              width={mode.width}
              height={mode.height}
              sessionKey={session.started_at}
              maxHeight="65vh"
              label={t('singleTracking.camera')}
              badge={<span className="font-mono text-white/70">{fmt(live?.fps['0'], 0)} fps</span>}
            >
              <LedOverlay width={mode.width} height={mode.height} result={result} />
            </CameraView>
          ) : (
            <div className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card">
              <Loader2 className="size-5 animate-spin text-muted-foreground" />
            </div>
          )
        ) : (
          <Card className="items-center justify-center border-dashed py-14 text-center">
            <CardContent className="flex flex-col items-center gap-3">
              <p className="text-sm text-muted-foreground">{t('singleTracking.idle')}</p>
              {startStop}
            </CardContent>
          </Card>
        )}

        <div className="grid grid-cols-3 content-start gap-3">
          <StatTile
            label="X"
            value={fmt(position?.[0])}
            unit="cm"
            tone={position ? 'default' : 'muted'}
          />
          <StatTile
            label="Y"
            value={fmt(position?.[1])}
            unit="cm"
            tone={position ? 'default' : 'muted'}
          />
          <StatTile
            label="Z"
            value={fmt(position?.[2])}
            unit="cm"
            tone={position ? 'default' : 'muted'}
          />
          <StatTile
            className="col-span-3"
            label={t('tracking.sending')}
            value={position ? t('singleTracking.headPosition') : t('singleTracking.noLeds')}
            tone={position ? 'good' : 'muted'}
            hint={
              live
                ? `${live.udp.ip}:${live.udp.port} · ${live.udp.sent} ${t('tracking.packets')}`
                : undefined
            }
          />
          <StatTile
            label={t('singleTracking.leds')}
            value={live ? nLeds : '–'}
            tone={!live ? 'muted' : nLeds === 3 ? 'good' : nLeds > 3 ? 'warn' : 'bad'}
          />
          <StatTile
            label={t('tracking.detection')}
            value={live ? fmt(live.stats.detection_rate * 100, 0) : '–'}
            unit="%"
            tone={
              !live
                ? 'muted'
                : live.stats.detection_rate > 0.9
                  ? 'good'
                  : live.stats.detection_rate > 0.5
                    ? 'warn'
                    : 'bad'
            }
          />
          <StatTile label={t('tracking.yaw')} value={fmt(result?.yaw_deg, 0)} unit="°" />
          <StatTile label="FPS" value={fmt(live?.fps['0'], 0)} />
          <StatTile
            label={t('tracking.processing')}
            value={fmt(live?.stats.process_ms, 1)}
            unit="ms"
          />
          <StatTile
            label={t('tracking.outliers')}
            value={result?.rejected ? t('tracking.rejected') : '0'}
            tone={result?.rejected ? 'warn' : 'muted'}
          />
          <StatTile label={t('singleTracking.pitch')} value={fmt(result?.pitch_deg, 0)} unit="°" />
          <StatTile label={t('singleTracking.roll')} value={fmt(result?.roll_deg, 0)} unit="°" />
          <StatTile
            label={t('singleTracking.fit')}
            value={fmt(result?.error_px, 1)}
            unit="px"
            tone={result?.error_px == null ? 'muted' : result.error_px < 2 ? 'good' : 'warn'}
            hint={t('singleTracking.fitHint')}
          />
        </div>
      </div>

      {/* the tracked point in front of the screens of the Unity scene */}
      {hasScreens && screens && (
        <Card className="gap-0 overflow-hidden py-0">
          <CardHeader className="border-b py-3 [.border-b]:pb-3">
            <CardTitle className="text-sm">{t('tracking.scene')}</CardTitle>
          </CardHeader>
          <div className="h-[24rem]">
            <Scene3D tracking={{ eye: position }} screens={{ screens: screens.screens }} />
          </div>
        </Card>
      )}
    </div>
  )
}
