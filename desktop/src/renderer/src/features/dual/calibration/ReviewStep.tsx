import { Check, Loader2, RotateCcw, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { CameraView } from '@renderer/components/camera/CameraView'
import { Scene3D } from '@renderer/components/scene/Scene3D'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useApi, unwrap, type Schemas } from '@renderer/lib/api'
import {
  queryKeys,
  useGeometry,
  type CalibrationStatus,
  type SessionStatus
} from '@renderer/lib/queries'
import { calibrationKeys } from '@renderer/lib/queryKeys'
import { cn } from '@renderer/lib/utils'

/** Step 5: check the result - key figures, live images, 3D view, restore. */
export function ReviewStep({
  session,
  status
}: {
  session: SessionStatus | null
  status: CalibrationStatus | undefined
}): React.JSX.Element {
  const { t } = useTranslation()
  const api = useApi()
  const queryClient = useQueryClient()
  const geometry = useGeometry(Boolean(status?.stereo))
  const restore = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/dual/calibration/restore')),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: calibrationKeys.status })
      void queryClient.invalidateQueries({ queryKey: queryKeys.geometry })
      toast.success(t('review.restored'))
    },
    onError: (err) => toast.error(err.message)
  })

  const g = geometry.data
  const items = [
    {
      done: status?.intrinsic_a,
      label: t('calibration.steps.intrinsic_a'),
      value: status?.camera_a
        ? `f = ${status.camera_a.focal_px.toFixed(0)} px · ${status.camera_a.image_size?.join('×')}`
        : null
    },
    {
      done: status?.intrinsic_b,
      label: t('calibration.steps.intrinsic_b'),
      value: status?.camera_b
        ? `f = ${status.camera_b.focal_px.toFixed(0)} px · ${status.camera_b.image_size?.join('×')}`
        : null
    },
    {
      done: status?.stereo,
      label: t('calibration.steps.stereo'),
      value: null
    },
    {
      done: status?.world,
      label: t('calibration.steps.world'),
      value: status?.world ? t('review.worldSet') : t('review.worldDefault')
    }
  ]

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {(['a', 'b'] as const).map((role) => {
            const mode = session?.modes[role]
            if (!mode || !session)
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
                label={t('tracking.camera', { role: role.toUpperCase() })}
              />
            )
          })}
        </div>
        <Card className="gap-0 overflow-hidden py-0">
          <div className="h-[22rem]">
            {g ? (
              <Scene3D geometry={g} />
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
                {t('tracking.noGeometry')}
              </div>
            )}
          </div>
        </Card>
      </div>

      <Card className="h-fit gap-0 py-0">
        <CardHeader className="border-b py-3 [.border-b]:pb-3">
          <CardTitle className="text-sm">{t('calibration.steps.review')}</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 py-4">
          {items.map((it) => (
            <div key={it.label} className="flex items-center gap-2 text-sm">
              <span
                className={cn(
                  'flex size-5 items-center justify-center rounded-full',
                  it.done ? 'bg-success/20 text-success' : 'bg-muted text-muted-foreground'
                )}
              >
                {it.done ? <Check className="size-3" /> : <X className="size-3" />}
              </span>
              <span className="flex-1">{it.label}</span>
              {it.value && (
                <span className="font-mono text-xs text-muted-foreground">{it.value}</span>
              )}
            </div>
          ))}
          {status?.report && (
            <div className="mt-2 flex flex-col gap-3">
              <OffsetTable title={t('review.pair')} offset={status.report.pair} />
              {status.report.origin === 'other' && (
                <>
                  <OffsetTable title={t('review.aToOrigin')} offset={status.report.a_to_origin} />
                  <OffsetTable title={t('review.bToOrigin')} offset={status.report.b_to_origin} />
                </>
              )}
              <p className="text-xs text-muted-foreground">{t('review.measureHint')}</p>
            </div>
          )}
          {status?.has_backup && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => restore.mutate()}
              disabled={restore.isPending}
            >
              <RotateCcw />
              {t('review.restore')}
            </Button>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

/** Position offset per coordinate and angle per axis of a camera. */
function OffsetTable({
  title,
  offset
}: {
  title: string
  offset: Schemas['CameraOffset']
}): React.JSX.Element {
  const { t } = useTranslation()
  const rows = [
    { labels: ['X', 'Y', 'Z'], values: offset.offset_cm, unit: 'cm' },
    {
      labels: [t('review.yaw'), t('review.pitch'), t('review.roll')],
      values: offset.angles_deg,
      unit: '°'
    }
  ]
  return (
    <div className="flex flex-col gap-2 rounded-md bg-background/50 p-2.5">
      <h4 className="text-xs font-medium">{title}</h4>
      {rows.map((row) => (
        <div key={row.unit} className="grid grid-cols-3 gap-2">
          {row.labels.map((label, i) => (
            <div key={label} className="flex flex-col">
              <span className="text-[11px] text-muted-foreground">{label}</span>
              <span className="font-mono text-xs">
                {row.values[i].toFixed(1)} {row.unit}
              </span>
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}
