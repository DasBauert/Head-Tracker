import { useState } from 'react'
import { Copy, Crosshair, Loader2, Target, Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { CameraView, type ImagePoint } from '@renderer/components/camera/CameraView'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useApi, unwrap } from '@renderer/lib/api'
import { useCalibrationStatus, useUpdateSettings } from '@renderer/lib/queries'
import { usePreview } from '@renderer/lib/usePreview'

interface Measured {
  id: number
  position: number[]
  depths: [number, number]
}

const fmt = (v: number[]): string => v.map((x) => x.toFixed(1)).join(' / ')
const dist = (a: number[], b: number[]): number => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])

/**
 * Tool: click the same physical point in both cameras -> its world coordinates.
 * For checking the calibration (compare distances with a tape measure) or e.g.
 * to set the target point.
 */
export function MeasurePage(): React.JSX.Element {
  const { t } = useTranslation()
  const api = useApi()
  const preview = usePreview('dual')
  const status = useCalibrationStatus()
  const updateSettings = useUpdateSettings('dual')
  const [clicks, setClicks] = useState<Record<string, ImagePoint>>({})
  const [points, setPoints] = useState<Measured[]>([])
  const [busy, setBusy] = useState(false)
  const session = preview.session

  const click = async (role: string, p: ImagePoint): Promise<void> => {
    const next = { ...clicks, [role]: p }
    setClicks(next)
    if (!next.a || !next.b) return
    setBusy(true)
    try {
      const r = unwrap(
        await api.POST('/api/dual/measure', {
          body: { pt_a: [next.a.x, next.a.y], pt_b: [next.b.x, next.b.y] }
        })
      )
      if (r.position) {
        setPoints((ps) => [
          { id: Date.now(), position: r.position!, depths: [r.depth_a_cm, r.depth_b_cm] },
          ...ps
        ])
      } else {
        toast.error(r.error ?? t('measure.failed'))
      }
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setClicks({})
      setBusy(false)
    }
  }

  if (status.data && !status.data.stereo) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
          {t('measure.needsCalibration')}
        </p>
      </div>
    )
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader title={t('pages.measure.title')} description={t('measure.description')} />
      <p className="flex items-center gap-2 rounded-md border border-primary/40 bg-primary/10 px-3 py-2 text-sm text-primary">
        <Crosshair className="size-4" />
        {!clicks.a && !clicks.b
          ? t('measure.hintStart')
          : clicks.a
            ? t('measure.hintB')
            : t('measure.hintA')}
      </p>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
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
            const c = clicks[role]
            const s = mode.width / 320
            return (
              <CameraView
                key={role}
                role={role}
                width={mode.width}
                height={mode.height}
                sessionKey={session.started_at}
                label={t('tracking.camera', { role: role.toUpperCase() })}
                cursor={busy ? 'progress' : 'crosshair'}
                onImagePick={(p) => !busy && void click(role, p)}
              >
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

        <Card className="h-fit gap-0 py-0">
          <CardHeader className="border-b py-3 [.border-b]:pb-3">
            <CardTitle className="text-sm">{t('measure.points')}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2 py-4">
            {points.length === 0 && (
              <p className="text-xs text-muted-foreground">{t('measure.empty')}</p>
            )}
            {points.map((p, i) => {
              const prev = points[i + 1]
              return (
                <div
                  key={p.id}
                  className="flex flex-col gap-1 rounded-md border bg-background/50 p-2.5"
                >
                  <div className="flex items-center gap-1">
                    <span className="selectable flex-1 font-mono text-sm">{fmt(p.position)}</span>
                    <Button
                      size="icon"
                      variant="ghost"
                      className="size-7"
                      title={t('measure.copy')}
                      onClick={() =>
                        void navigator.clipboard.writeText(
                          p.position.map((x) => x.toFixed(1)).join(', ')
                        )
                      }
                    >
                      <Copy />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      className="size-7"
                      title={t('measure.useAsTarget')}
                      onClick={() =>
                        updateSettings.mutate(
                          {
                            target_point_cm: p.position.map((x) => Math.round(x * 10) / 10) as [
                              number,
                              number,
                              number
                            ]
                          },
                          {
                            onSuccess: () =>
                              toast.success(t('measure.targetSet', { xyz: fmt(p.position) }))
                          }
                        )
                      }
                    >
                      <Target />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      className="size-7"
                      onClick={() => setPoints(points.filter((q) => q.id !== p.id))}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                  <span className="text-xs text-muted-foreground">
                    {t('measure.depths', { a: p.depths[0].toFixed(0), b: p.depths[1].toFixed(0) })}
                    {prev &&
                      ` · ${t('measure.distance', { cm: dist(p.position, prev.position).toFixed(1) })}`}
                  </span>
                </div>
              )
            })}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
