import { AlertTriangle, Loader2, Play, Square, XCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { CameraView } from '@renderer/components/camera/CameraView'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Scene3D } from '@renderer/components/scene/Scene3D'
import { StatTile } from '@renderer/components/stats/StatTile'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { useGeometry, useScreens, useSettings } from '@renderer/lib/queries'
import { useSessionControl } from '@renderer/lib/useSessionControl'
import { useTelemetry } from '@renderer/lib/telemetry'
import { useTrackingBlockers } from '@renderer/lib/useTrackingBlockers'
import { AdaptiveHsvTest } from './AdaptiveHsvTest'
import { TrackOverlay, type DualTrackResult } from './TrackOverlay'

interface TrackTelemetry {
  fps: Record<string, number>
  result: DualTrackResult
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

export function TrackingPage(): React.JSX.Element {
  const { t } = useTranslation()
  const control = useSessionControl('dual', 'track')
  const { session } = control
  const settings = useSettings('dual').data
  const geometry = useGeometry()
  const screens = useScreens('dual').data
  const telemetry = useTelemetry<TrackTelemetry>('track')
  const running = session?.state === 'running'
  const live = running ? telemetry : null
  const result = live?.result ?? null
  // is something still missing (cameras, calibration)? then lock the start and guide there
  const { blocked, notice } = useTrackingBlockers('dual')
  const warnings = [...new Set([...(session?.warnings ?? []), ...(live?.warnings ?? [])])]

  const position = result?.send
  const positionLabel =
    result?.eye_method === 'two_markers'
      ? t('tracking.eyeTwoMarkers')
      : result?.eye_method === 'held'
        ? t('tracking.eyeHeld')
        : result?.eye_method === 'target'
          ? t('tracking.eyeTarget')
          : result?.send
            ? t('tracking.markerOnly')
            : result?.mismatch
              ? t('tracking.noPair')
              : t('tracking.noMarker')

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      {control.dialog}
      <PageHeader
        title={t('pages.tracking.title')}
        description={t('tracking.description')}
        actions={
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
        }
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

      {/* camera images */}
      {session && session.state !== 'error' ? (
        <div className="grid grid-cols-1 justify-items-center gap-4 xl:grid-cols-2">
          {(['a', 'b'] as const).map((role) => {
            const mode = session.modes[role]
            if (!mode)
              return (
                <div
                  key={role}
                  className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card"
                >
                  <Loader2 className="size-5 animate-spin text-muted-foreground" />
                </div>
              )
            return (
              <CameraView
                key={role}
                role={role}
                width={mode.width}
                height={mode.height}
                sessionKey={session.started_at}
                maxHeight="40vh"
                label={t('tracking.camera', { role: role.toUpperCase() })}
                badge={
                  <span className="font-mono text-white/70">{fmt(live?.fps[role], 0)} fps</span>
                }
              >
                <TrackOverlay
                  role={role}
                  width={mode.width}
                  height={mode.height}
                  result={result}
                  zones={role === 'a' ? settings?.exclude_zones_a : settings?.exclude_zones_b}
                />
              </CameraView>
            )
          })}
        </div>
      ) : (
        !blocked && (
          <Card className="items-center border-dashed py-14 text-center">
            <CardContent className="flex flex-col items-center gap-3">
              <p className="text-sm text-muted-foreground">{t('tracking.idle')}</p>
              <Button onClick={control.start} disabled={control.starting || blocked}>
                {control.starting ? <Loader2 className="animate-spin" /> : <Play />}
                {t('tracking.start')}
              </Button>
            </CardContent>
          </Card>
        )
      )}

      <AdaptiveHsvTest status={result?.adaptive_hsv} />

      {/* key figures + 3D */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,26rem)_1fr]">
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
            value={positionLabel}
            tone={result?.send ? 'good' : 'muted'}
            hint={
              live
                ? `${live.udp.ip}:${live.udp.port} · ${live.udp.sent} ${t('tracking.packets')}`
                : undefined
            }
          />
          <StatTile label={t('tracking.yaw')} value={fmt(result?.yaw_deg, 0)} unit="°" />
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
          <StatTile
            label={t('tracking.processing')}
            value={fmt(live?.stats.process_ms, 1)}
            unit="ms"
          />
          <StatTile label={t('tracking.fpsA')} value={fmt(live?.fps.a, 0)} />
          <StatTile label={t('tracking.fpsB')} value={fmt(live?.fps.b, 0)} />
          <StatTile
            label={t('tracking.outliers')}
            value={
              result?.mismatch
                ? t('tracking.mismatch')
                : result?.rejected
                  ? t('tracking.rejected')
                  : '0'
            }
            tone={result?.rejected || result?.mismatch ? 'warn' : 'muted'}
          />
          <StatTile
            label={t('tracking.pairError')}
            value={fmt(result?.pair_error_px, 1)}
            unit="px"
            tone={result?.mismatch ? 'warn' : 'muted'}
            hint={
              settings?.use_two_markers
                ? t('tracking.pairErrorB', { value: fmt(result?.pair_error2_px, 1) })
                : undefined
            }
          />
          {settings?.use_two_markers && (
            <StatTile
              label={t('tracking.markerDistance')}
              value={fmt(result?.marker_distance_cm, 1)}
              unit="cm"
              tone={result?.marker2_ignored ? 'warn' : 'muted'}
              hint={t('tracking.markerDistanceExpected', {
                value: fmt(Math.hypot(...(settings.marker_b_local_offset_cm ?? [0, 0, 0])), 1)
              })}
            />
          )}
        </div>

        <Card className="gap-0 overflow-hidden py-0">
          <CardHeader className="border-b py-3 [.border-b]:pb-3">
            <CardTitle className="text-sm">{t('tracking.scene')}</CardTitle>
          </CardHeader>
          <div className="h-[22rem]">
            {geometry.data || screens?.screens.some((s) => s.ok) ? (
              <Scene3D
                geometry={geometry.data ?? null}
                target={settings?.target_point_cm ?? undefined}
                tracking={{
                  marker: result?.marker_filtered,
                  marker2: result?.marker2_filtered,
                  eye: result?.eye,
                  yawDeg: result?.yaw_deg,
                  headForward: result?.head_forward,
                  headUp: result?.head_up
                }}
                screens={screens ? { screens: screens.screens } : undefined}
              />
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                {geometry.isLoading ? (
                  <Loader2 className="size-5 animate-spin" />
                ) : (
                  t('tracking.noGeometry')
                )}
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  )
}
