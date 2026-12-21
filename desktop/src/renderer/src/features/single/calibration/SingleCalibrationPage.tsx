import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, BookMarked, Check, Loader2, Ruler, Save, Square } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { useQueryClient } from '@tanstack/react-query'

import { CameraView } from '@renderer/components/camera/CameraView'
import { HelpButton } from '@renderer/components/layout/HelpButton'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { StatTile } from '@renderer/components/stats/StatTile'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Input } from '@renderer/components/ui/input'
import { Label } from '@renderer/components/ui/label'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { Stepper } from '@renderer/components/wizard/Stepper'
import { calibrationKeys } from '@renderer/lib/queryKeys'
import {
  useSession,
  useSessionAction,
  useStartSession,
  useStopSession
} from '@renderer/lib/queries'
import { useTelemetry } from '@renderer/lib/telemetry'
import { LedOverlay } from '../LedOverlay'

type Target = 'station1' | 'station2'
type Step = Target | 'result'

interface CalibTelemetry {
  points: number[][]
  leds: number[][] | null
  tracked_px: number[] | null
  measuring: Target | null
  progress: number | null
  distances: Partial<Record<Target, number>>
  measured: { station1?: number; station2?: number }
  result: {
    f1: number
    f2: number
    focal_px: number
    deviation_pct: number
    warning: boolean
  } | null
  known: {
    focal_px: number
    method: string
    created: string
    scaled: boolean
    from_setup: string | null
  } | null
  camera: string | null
  size: number[] | null
  samples_needed: number
}

const KIND = 'single_calib'
const DEFAULT_CM: Record<'station1' | 'station2', string> = { station1: '60', station2: '100' }
const fmtDate = (iso?: string | null): string => (iso ? new Date(iso).toLocaleDateString() : '?')

/**
 * Calibration wizard of the IR variant: two stations at a known distance ->
 * focal length of the camera. If the setup already has intrinsics for the
 * camera, nothing has to be measured. Nothing is saved until Apply.
 */
export function SingleCalibrationPage(): React.JSX.Element {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const sessionQuery = useSession()
  const start = useStartSession()
  const stop = useStopSession()
  const action = useSessionAction()
  const telemetry = useTelemetry<CalibTelemetry>(KIND)
  const [chosen, setChosen] = useState<Step | null>(null)
  const [cm, setCm] = useState(DEFAULT_CM)

  // keep our own session running; replace preview/errors, everything else only on request
  const current =
    sessionQuery.data && sessionQuery.data.state !== 'stopped' ? sessionQuery.data : null
  const mine = current && current.kind === KIND && current.state !== 'error' ? current : null
  const replaceable =
    !current ||
    current.state === 'error' ||
    (current.variant === 'single' && current.kind === 'preview')
  const blockedBy = !mine && !replaceable ? current : null
  const { mutate: startMutate, isPending } = start
  const shouldStart = sessionQuery.isSuccess && !mine && replaceable
  useEffect(() => {
    if (shouldStart && !isPending) startMutate({ variant: 'single', kind: KIND, replace: true })
  }, [shouldStart, isPending, startMutate])
  const latest = useRef(current)
  useEffect(() => {
    latest.current = current
  })
  const { mutate: stopMutate } = stop
  useEffect(
    () => () => {
      if (latest.current?.kind === KIND) stopMutate()
    },
    [stopMutate]
  )

  const live = mine?.state === 'running' && telemetry ? telemetry : null
  const measured = live?.measured ?? {}
  const result = live?.result ?? null
  const known = live?.known ?? null
  const mode = mine?.modes['0']
  const done: Record<Step, boolean> = {
    station1: measured.station1 !== undefined || (!!known && !result),
    station2: measured.station2 !== undefined || (!!known && !result),
    result: false
  }
  const step: Step = chosen ?? (known ? 'result' : 'station1')

  // after a measurement finishes, go to the next step automatically
  const wasMeasuring = useRef<Target | null>(null)
  useEffect(() => {
    const prev = wasMeasuring.current
    wasMeasuring.current = live?.measuring ?? null
    if (prev && !live?.measuring && live?.measured[prev] !== undefined) {
      setChosen(prev === 'station1' ? 'station2' : 'result')
    }
  }, [live?.measuring, live?.measured])

  const run = (
    name: string,
    payload: Record<string, unknown> = {},
    onDone?: (r: Record<string, unknown>) => void
  ): void =>
    action.mutate(
      { action: name, payload },
      { onSuccess: onDone, onError: (err) => toast.error(err.message) }
    )

  const measure = (target: Target): void =>
    run('measure', { target, distance_cm: Number(cm[target]) })

  const apply = (): void =>
    run('apply', {}, (r) => {
      toast.success(t('singleCalib.applied', { camera: String(r.camera) }))
      void queryClient.invalidateQueries({ queryKey: calibrationKeys.library })
    })

  const steps = (['station1', 'station2', 'result'] as const).map((id) => ({
    id,
    label: t(`singleCalib.steps.${id}`),
    done: done[id]
  }))
  const measuring = live?.measuring ?? null
  const ledsOk = !!live?.leds
  const warnings = mine?.warnings ?? []
  const helpId = `single-calibration-${step}`

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.calibration.title')}
        description={t('singleCalib.description')}
        helpId={helpId}
      />
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <Stepper steps={steps} current={step} onSelect={setChosen} />
        </div>
        <HelpButton id={helpId} labeled />
      </div>

      {blockedBy && (
        <Notice tone="warn" icon={AlertTriangle}>
          {t('singleCalib.blocked', { label: blockedBy.label })}{' '}
          <Button
            size="sm"
            variant="outline"
            className="ml-2 h-7"
            onClick={() => startMutate({ variant: 'single', kind: KIND, replace: true })}
          >
            {t('singleCalib.takeOver')}
          </Button>
        </Notice>
      )}
      {current?.state === 'error' && current.kind === KIND && (
        <Notice tone="bad" icon={AlertTriangle}>
          {current.error}
        </Notice>
      )}
      {known && (
        <Notice tone="good" icon={BookMarked}>
          {t(known.from_setup ? 'singleCalib.knownFrom' : 'singleCalib.known', {
            setup: known.from_setup,
            camera: live?.camera ?? '',
            f: known.focal_px.toFixed(0),
            method: t(`library.method.${known.method}`, { defaultValue: known.method }),
            date: fmtDate(known.created)
          })}
        </Notice>
      )}
      {warnings.map((w) => (
        <Notice key={w} tone="warn" icon={AlertTriangle}>
          {w}
        </Notice>
      ))}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_26rem]">
        {mine && mode ? (
          <CameraView
            role="0"
            width={mode.width}
            height={mode.height}
            sessionKey={mine.started_at}
            maxHeight="65vh"
            label={live?.camera ?? t('singleTracking.camera')}
            badge={
              <span className={ledsOk ? 'text-success' : 'text-warning'}>
                {t('singleCalib.ledsFound', { n: live?.points.length ?? 0 })}
              </span>
            }
          >
            <LedOverlay
              width={mode.width}
              height={mode.height}
              result={
                live ? { points: live.points, leds: live.leds, tracked_px: live.tracked_px } : null
              }
            />
          </CameraView>
        ) : (
          <div className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card">
            {!blockedBy && <Loader2 className="size-5 animate-spin text-muted-foreground" />}
          </div>
        )}

        <div className="flex flex-col gap-4">
          {step !== 'result' ? (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Ruler className="size-4" />
                  {t(`singleCalib.steps.${step}`)}
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                <p className="text-sm text-muted-foreground">{t(`singleCalib.hint.${step}`)}</p>
                {known && (
                  <p className="text-xs text-muted-foreground">{t('singleCalib.optional')}</p>
                )}
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="distance">{t('singleCalib.distance')}</Label>
                  <div className="flex items-center gap-2">
                    <Input
                      id="distance"
                      type="number"
                      min={10}
                      step={1}
                      value={cm[step]}
                      onChange={(e) => setCm((c) => ({ ...c, [step]: e.target.value }))}
                      className="w-28 font-mono"
                      disabled={measuring !== null}
                    />
                    <span className="text-sm text-muted-foreground">cm</span>
                  </div>
                  <Link
                    to="/single/rig"
                    className="text-xs text-primary underline-offset-2 hover:underline"
                  >
                    {t('singleCalib.originLink')}
                  </Link>
                </div>
                {measuring === step ? (
                  <div className="flex flex-col gap-2">
                    <div className="h-2 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full bg-primary transition-[width]"
                        style={{ width: `${(live?.progress ?? 0) * 100}%` }}
                      />
                    </div>
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>
                        {t('singleCalib.collecting', {
                          n: Math.round((live?.progress ?? 0) * (live?.samples_needed ?? 30)),
                          total: live?.samples_needed ?? 30
                        })}
                      </span>
                      <Button size="sm" variant="ghost" onClick={() => run('cancel')}>
                        <Square />
                        {t('common.cancel')}
                      </Button>
                    </div>
                    {!ledsOk && (
                      <p className="text-xs text-warning">{t('singleCalib.waitingLeds')}</p>
                    )}
                  </div>
                ) : (
                  <Button
                    onClick={() => measure(step)}
                    disabled={!live || measuring !== null || !(Number(cm[step]) > 0)}
                  >
                    {measured[step] !== undefined ? <Check /> : <Ruler />}
                    {measured[step] !== undefined
                      ? t('singleCalib.remeasure')
                      : t('singleCalib.measure')}
                  </Button>
                )}
                {measured[step] !== undefined && (
                  <p className="font-mono text-sm text-success">
                    {t('singleCalib.focalAt', {
                      f: measured[step].toFixed(0),
                      cm: live?.distances[step]
                    })}
                  </p>
                )}
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{t('singleCalib.steps.result')}</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                <div className="grid grid-cols-2 gap-3">
                  {result ? (
                    <>
                      <StatTile label="f₁" value={result.f1.toFixed(0)} unit="px" />
                      <StatTile label="f₂" value={result.f2.toFixed(0)} unit="px" />
                      <StatTile
                        label={t('singleCalib.deviation')}
                        value={result.deviation_pct.toFixed(1)}
                        unit="%"
                        tone={result.warning ? 'warn' : 'good'}
                      />
                      <StatTile
                        label={t('singleCalib.focal')}
                        value={result.focal_px.toFixed(0)}
                        unit="px"
                      />
                    </>
                  ) : (
                    <StatTile
                      className="col-span-2"
                      label={t('singleCalib.focal')}
                      value={known ? known.focal_px.toFixed(0) : '–'}
                      unit="px"
                      tone={known ? 'default' : 'muted'}
                      hint={known ? t('singleCalib.fromLibrary') : t('singleCalib.needStations')}
                    />
                  )}
                </div>
                {result?.warning && (
                  <Notice tone="warn" icon={AlertTriangle}>
                    {t('singleCalib.deviationWarning')}
                  </Notice>
                )}
                <Button onClick={apply} disabled={!result || action.isPending}>
                  <Save />
                  {t('singleCalib.apply', {
                    res: mode ? `${mode.width}×${mode.height}` : ''
                  })}
                </Button>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle className="text-sm">{t('singleCalib.stored')}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-1.5 font-mono text-xs">
              <div className="flex justify-between gap-3">
                <span className="text-muted-foreground">{t('singleCalib.focal')}</span>
                <span>{known ? `${known.focal_px.toFixed(0)} px` : '–'}</span>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
