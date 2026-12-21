import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, Check, Loader2, MousePointerClick, RotateCcw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { CameraView, type ImagePoint } from '@renderer/components/camera/CameraView'
import { NumberInput } from '@renderer/components/settings/NumberInput'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useApi, unwrap } from '@renderer/lib/api'
import { queryKeys } from '@renderer/lib/queries'
import { calibrationKeys } from '@renderer/lib/queryKeys'
import type { CalibrationStatus, SessionStatus } from '@renderer/lib/queries'
import { cn } from '@renderer/lib/utils'

type Pair = 'XY' | 'XZ' | 'YZ'
type Mode = 'cam_a' | 'cam_b' | 'click' | 'enter'
type Pt = [number, number]

interface AxisResult {
  direction: number[] | null
  length_cm: number | null
  plane_angle_deg: number
  error: string | null
  warnings: string[]
}
interface AxisState {
  method: 'edge' | 'camera'
  a: Pt[]
  b: Pt[]
  result: AxisResult | null
}
interface OriginPoint {
  a: Pt | null
  b: Pt | null
  raw: number[] | null
  error: string | null
}
type Target = { kind: 'axis'; name: string } | { kind: 'origin' } | null

interface Preview {
  R: number[][]
  t: number[]
  axis_angle_deg: number | null
  camera_tilt_deg: number | null
  warnings: string[]
  report: { camera_a: number[]; camera_b: number[]; height_difference_cm: number }
}

const AXIS_COLORS: Record<string, string> = { X: '#ef4444', Y: '#22c55e', Z: '#3b82f6' }
const emptyAxis = (): AxisState => ({ method: 'edge', a: [], b: [], result: null })
const emptyPoint: OriginPoint = { a: null, b: null, raw: null, error: null }

/** Step 4: world origin - a camera's position and axes, or own axes with a clicked or entered origin. */
export function WorldStep({
  session,
  status,
  onApplied
}: {
  session: SessionStatus | null
  status: CalibrationStatus | undefined
  onApplied: () => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const api = useApi()
  const queryClient = useQueryClient()
  const [mode, setMode] = useState<Mode>(status?.report?.origin === 'cam_b' ? 'cam_b' : 'cam_a')
  const [pair, setPair] = useState<Pair>('XY')
  const names = pair.split('')
  const [axes, setAxes] = useState<Record<string, AxisState>>({
    X: emptyAxis(),
    Y: emptyAxis(),
    Z: emptyAxis()
  })
  const [point, setPoint] = useState<OriginPoint>(emptyPoint)
  const [xyz, setXyz] = useState<[number, number, number]>([0, 0, 0])
  const [target, setTarget] = useState<Target>(null)
  const [preview, setPreview] = useState<{ key: string; data: Preview } | null>(null)
  const hints = status?.axis_hints ?? {}

  const axisReady = (n: string): boolean =>
    axes[n].method === 'camera' || Boolean(axes[n].result?.direction)
  const ownAxes = mode === 'click' || mode === 'enter'
  const ready = ownAxes && names.every(axisReady) && (mode === 'enter' || Boolean(point.raw))

  const axesKey = JSON.stringify(axes)
  const pointKey = JSON.stringify(point.raw)
  const xyzKey = JSON.stringify(xyz)
  const request = useMemo(() => {
    if (mode === 'cam_a') return { camera: 'a' }
    if (mode === 'cam_b') return { camera: 'b' }
    if (!ready) return null
    return {
      pair,
      axes: Object.fromEntries(
        names.map((n) => [n, axes[n].method === 'camera' ? null : axes[n].result!.direction])
      ),
      origin: mode === 'click' ? { mode: 'point', raw: point.raw } : { mode: 'manual', xyz }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- axes/origin via their JSON keys
  }, [mode, ready, pair, axesKey, pointKey, xyzKey])
  const requestKey = JSON.stringify(request)

  // compute the preview automatically as soon as everything is defined
  useEffect(() => {
    if (!request) return
    let alive = true
    api
      .POST('/api/dual/world/preview', { body: request as never })
      .then((r) => alive && setPreview({ key: requestKey, data: unwrap(r) as unknown as Preview }))
      .catch((err) => alive && toast.error(String(err.message)))
    return () => {
      alive = false
    }
  }, [api, request, requestKey])
  // never the preview of an earlier choice: Apply saves what is shown
  const shownPreview = request && preview?.key === requestKey ? preview.data : null

  const apply = useMutation({
    mutationFn: async (world: { R: number[][]; t: number[] }) =>
      unwrap(await api.POST('/api/dual/world/apply', { body: { world } as never })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: calibrationKeys.status })
      void queryClient.invalidateQueries({ queryKey: queryKeys.geometry })
      // a new origin converts the measured screen points (backend)
      void queryClient.invalidateQueries({ queryKey: queryKeys.screensAll })
      toast.success(t('calibration.applied'))
      onApplied()
    },
    onError: (err) => toast.error(err.message)
  })

  // --- Klicks in den Kamerabildern ---
  const click = async (role: string, p: ImagePoint): Promise<void> => {
    const pt: Pt = [p.x, p.y]
    if (target?.kind === 'axis') {
      const ax = axes[target.name]
      if (role === 'a' && ax.a.length < 2) {
        setAxes({ ...axes, [target.name]: { ...ax, a: [...ax.a, pt], result: null } })
      } else if (role === 'b' && ax.a.length === 2 && ax.b.length < 2) {
        const b = [...ax.b, pt]
        let result: AxisResult | null = null
        if (b.length === 2) {
          result = unwrap(
            await api.POST('/api/dual/world/axis', { body: { pts_a: ax.a, pts_b: b } as never })
          ) as unknown as AxisResult
          setTarget(null)
        }
        setAxes({ ...axes, [target.name]: { ...ax, b, result } })
      }
    } else if (target?.kind === 'origin') {
      const next: OriginPoint = {
        ...point,
        [role]: pt,
        raw: null,
        error: null
      }
      if (next.a && next.b) {
        const r = unwrap(
          await api.POST('/api/dual/world/point', { body: { pt_a: next.a, pt_b: next.b } as never })
        ) as unknown as { raw: number[] | null; error: string | null }
        next.raw = r.raw
        next.error = r.error
        if (r.raw) setTarget(null)
        else {
          next.a = null
          next.b = null
        }
      }
      setPoint(next)
    }
  }

  const instruction = (): string | null => {
    if (target?.kind === 'axis') {
      const ax = axes[target.name]
      const [first, second] = hints[target.name] ?? ['', '']
      if (ax.a.length < 2)
        return t('world.clickA', {
          axis: target.name,
          n: ax.a.length + 1,
          where: ax.a.length === 0 ? first : second
        })
      return t('world.clickB', { axis: target.name, n: ax.b.length + 1 })
    }
    if (target?.kind === 'origin') return !point.a ? t('world.originA') : t('world.originB')
    return null
  }

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
      <div className="flex flex-col gap-3">
        {instruction() && (
          <p className="flex items-center gap-2 rounded-md border border-primary/40 bg-primary/10 px-3 py-2 text-sm text-primary">
            <MousePointerClick className="size-4" />
            {instruction()}
          </p>
        )}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {(['a', 'b'] as const).map((role) => {
            const camMode = session?.modes[role]
            if (!camMode || !session)
              return (
                <div
                  key={role}
                  className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card"
                >
                  <Loader2 className="size-5 animate-spin text-muted-foreground" />
                </div>
              )
            const stroke = camMode.width / 320
            const activeAxis = target?.kind === 'axis' ? axes[target.name] : null
            return (
              <CameraView
                key={role}
                role={role}
                width={camMode.width}
                height={camMode.height}
                sessionKey={session.started_at}
                label={t('tracking.camera', { role: role.toUpperCase() })}
                onImagePointerDown={target ? (p) => void click(role, p) : undefined}
              >
                {/* clicks of the axis currently being edited */}
                {(activeAxis ? [activeAxis] : []).map((ax) => {
                  const pts = role === 'a' ? ax.a : ax.b
                  return (
                    <g key="clicks">
                      {pts.length === 2 && (
                        <line
                          x1={pts[0][0]}
                          y1={pts[0][1]}
                          x2={pts[1][0]}
                          y2={pts[1][1]}
                          stroke="#22d3ee"
                          strokeWidth={stroke}
                        />
                      )}
                      {pts.map((p, i) => (
                        <g key={i}>
                          <circle
                            cx={p[0]}
                            cy={p[1]}
                            r={stroke * 4}
                            fill="none"
                            stroke="#22d3ee"
                            strokeWidth={stroke * 1.5}
                          />
                          <text
                            x={p[0] + stroke * 6}
                            y={p[1] - stroke * 5}
                            fill="#22d3ee"
                            fontSize={stroke * 10}
                          >
                            {i + 1}
                          </text>
                        </g>
                      ))}
                    </g>
                  )
                })}
                {mode === 'click' && point[role] && (
                  <circle
                    cx={point[role]![0]}
                    cy={point[role]![1]}
                    r={stroke * 5}
                    fill="none"
                    stroke="#facc15"
                    strokeWidth={stroke * 1.5}
                  />
                )}
              </CameraView>
            )
          })}
        </div>
      </div>

      <Card className="h-fit gap-0 py-0">
        <CardHeader className="border-b py-3 [.border-b]:pb-3">
          <CardTitle className="text-sm">{t('calibration.steps.world')}</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-5 py-4">
          <p className="text-xs leading-relaxed text-muted-foreground">{t('world.intro')}</p>
          <Segmented
            value={mode}
            onChange={(m) => {
              setMode(m)
              setTarget(null)
            }}
            options={[
              { value: 'cam_a', label: t('world.modeCamA') },
              { value: 'cam_b', label: t('world.modeCamB') },
              { value: 'click', label: t('world.modeClick') },
              { value: 'enter', label: t('world.modeEnter') }
            ]}
          />
          {status?.report && (
            <p className="text-xs text-muted-foreground">
              {t('world.saved', {
                origin: status.world
                  ? t(`world.savedOrigin.${status.report.origin}`)
                  : t('world.savedDefault')
              })}
            </p>
          )}

          {!ownAxes && (
            <p className="text-xs leading-relaxed text-muted-foreground">
              {t('world.cameraHint', { camera: mode === 'cam_a' ? 'A' : 'B' })}
            </p>
          )}

          {ownAxes && (
            <Section title={t('world.axesTitle')}>
              <Segmented
                value={pair}
                onChange={(p) => {
                  setPair(p)
                  setTarget(null)
                }}
                options={(['XY', 'XZ', 'YZ'] as const).map((p) => ({
                  value: p,
                  label: `${p[0]} & ${p[1]}`
                }))}
              />
              {names.map((n) => (
                <AxisRow
                  key={n}
                  name={n}
                  axis={axes[n]}
                  active={target?.kind === 'axis' && target.name === n}
                  onMethod={(method) => {
                    setAxes({ ...axes, [n]: { ...emptyAxis(), method } })
                    if (target?.kind === 'axis' && target.name === n) setTarget(null)
                  }}
                  onClickEdge={() => {
                    setAxes({ ...axes, [n]: emptyAxis() })
                    setTarget({ kind: 'axis', name: n })
                  }}
                />
              ))}
              <p className="text-xs text-muted-foreground">{t('world.thirdAxis')}</p>
            </Section>
          )}

          {mode === 'click' && (
            <Section title={t('world.originTitle')}>
              <div className="flex items-center gap-2 text-xs">
                {point.raw ? (
                  <span className="flex-1 text-success">{t('world.originSet')}</span>
                ) : (
                  <span className="flex-1 text-muted-foreground">
                    {point.error ?? t('world.originPending')}
                  </span>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setPoint(emptyPoint)
                    setTarget({ kind: 'origin' })
                  }}
                >
                  <MousePointerClick />
                  {point.raw ? t('world.redo') : t('world.clickPoint')}
                </Button>
              </div>
            </Section>
          )}

          {mode === 'enter' && (
            <Section title={t('world.originTitle')}>
              <div className="flex gap-2">
                {(['X', 'Y', 'Z'] as const).map((n, i) => (
                  <label
                    key={n}
                    className="flex items-center gap-1.5 text-xs text-muted-foreground"
                  >
                    {n}
                    <NumberInput
                      className="w-20"
                      schema={{ type: 'number' }}
                      value={xyz[i]}
                      onChange={(v) => {
                        const next = [...xyz] as [number, number, number]
                        next[i] = v ?? 0
                        setXyz(next)
                      }}
                    />
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">{t('world.manualHint')}</p>
            </Section>
          )}

          {shownPreview && (
            <Section title={t('world.previewTitle')}>
              <Report preview={shownPreview} />
              {shownPreview.warnings.map((w) => (
                <p key={w} className="flex gap-2 text-xs text-warning">
                  <AlertTriangle className="size-4 shrink-0" />
                  {w}
                </p>
              ))}
            </Section>
          )}

          <Button
            onClick={() => shownPreview && apply.mutate({ R: shownPreview.R, t: shownPreview.t })}
            disabled={!shownPreview || apply.isPending}
          >
            <Check />
            {t('calibration.apply')}
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}

function Section({
  title,
  children
}: {
  title: string
  children: React.ReactNode
}): React.JSX.Element {
  return (
    <div className="flex flex-col gap-3 border-t pt-4">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
        {title}
      </h3>
      {children}
    </div>
  )
}

function AxisRow({
  name,
  axis,
  active,
  onMethod,
  onClickEdge
}: {
  name: string
  axis: AxisState
  active: boolean
  onMethod: (m: 'edge' | 'camera') => void
  onClickEdge: () => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const r = axis.result
  return (
    <div
      className={cn(
        'flex flex-col gap-2 rounded-md border p-2.5',
        active && 'border-primary/50 bg-primary/5'
      )}
    >
      <div className="flex items-center gap-2">
        <span className="w-5 font-mono font-bold" style={{ color: AXIS_COLORS[name] }}>
          {name}
        </span>
        <Segmented
          className="flex-1"
          value={axis.method}
          onChange={onMethod}
          options={[
            { value: 'edge', label: t('world.edge') },
            { value: 'camera', label: t('world.cameraAxis') }
          ]}
        />
      </div>
      {axis.method === 'camera' && (
        <p className="text-xs text-muted-foreground">{t('world.cameraAxisHint')}</p>
      )}
      {axis.method === 'edge' && (
        <div className="flex items-center gap-2 text-xs">
          <span
            className={cn(
              'flex-1',
              r?.error
                ? 'text-destructive'
                : r?.direction
                  ? 'text-success'
                  : 'text-muted-foreground'
            )}
          >
            {r?.error ??
              (r?.direction
                ? t('world.edgeOk', {
                    length: r.length_cm?.toFixed(0),
                    plane: r.plane_angle_deg.toFixed(0)
                  })
                : active
                  ? t('world.edgeClicking')
                  : t('world.edgePending'))}
          </span>
          <Button size="sm" variant="outline" onClick={onClickEdge}>
            {r ? <RotateCcw /> : <MousePointerClick />}
            {r ? t('world.redo') : t('world.clickEdge')}
          </Button>
        </div>
      )}
      {r?.warnings.map((w) => (
        <p key={w} className="text-xs text-warning">
          {w}
        </p>
      ))}
    </div>
  )
}

function Report({ preview }: { preview: Preview }): React.JSX.Element {
  const { t } = useTranslation()
  const fmt = (v: number[]): string => v.map((x) => x.toFixed(0)).join(' / ')
  return (
    <div className="flex flex-col gap-1.5 rounded-md bg-background/50 p-2.5 font-mono text-xs">
      <div className="flex justify-between">
        <span className="text-muted-foreground">{t('world.cameraAPos')}</span>
        {fmt(preview.report.camera_a)}
      </div>
      <div className="flex justify-between">
        <span className="text-muted-foreground">{t('world.cameraBPos')}</span>
        {fmt(preview.report.camera_b)}
      </div>
      <div className="flex justify-between">
        <span className="text-muted-foreground">{t('world.heightDiff')}</span>
        {preview.report.height_difference_cm.toFixed(1)} cm
      </div>
      {preview.axis_angle_deg !== null && (
        <div className="flex justify-between">
          <span className="text-muted-foreground">{t('world.axisAngle')}</span>
          {preview.axis_angle_deg.toFixed(1)}°
        </div>
      )}
      {preview.camera_tilt_deg !== null && (
        <div className="flex justify-between">
          <span className="text-muted-foreground">{t('world.cameraTilt')}</span>
          {preview.camera_tilt_deg.toFixed(1)}°
        </div>
      )}
      <p className="mt-1 font-sans text-muted-foreground">{t('world.measureHint')}</p>
    </div>
  )
}
