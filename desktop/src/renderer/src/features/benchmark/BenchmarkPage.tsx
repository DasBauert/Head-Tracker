import { useState } from 'react'
import { Gauge, Info, Loader2, Play, Square } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useTelemetry } from '@renderer/lib/telemetry'
import { useSessionControl } from '@renderer/lib/useSessionControl'
import { cn } from '@renderer/lib/utils'
import type { Variant } from '@renderer/nav'

interface StageResult {
  id: string
  roles: string[]
  requested_fps: number
  fps: number
  frame_ms: number
  frame_ms_p95: number
  work_ms: number | null
  /** how far apart the frames of a set were captured (several cameras only) */
  pair_offset_ms?: number | null
}

interface BenchTelemetry {
  stage: string | null
  progress: number
  stages: string[]
  seconds: number
  results: StageResult[]
}

/** Derive hints from the results - what do the numbers mean? */
function insights(
  results: StageResult[],
  t: (k: string, o?: Record<string, unknown>) => string
): string[] {
  const by = Object.fromEntries(results.map((r) => [r.id, r]))
  const out: string[] = []
  const single = Math.min(by.camera_a?.fps ?? Infinity, by.camera_b?.fps ?? Infinity)
  if (by.both && single !== Infinity && by.both.fps < single * 0.85) {
    out.push(t('benchmark.insightUsb', { both: by.both.fps.toFixed(0), single: single.toFixed(0) }))
  }
  for (const r of results) {
    if (r.fps < r.requested_fps * 0.85 && !r.work_ms) {
      out.push(
        t('benchmark.insightCamera', {
          stage: t(`benchmark.stages.${r.id}`),
          fps: r.fps.toFixed(0),
          req: r.requested_fps
        })
      )
      break
    }
  }
  const heavy = results.find((r) => r.work_ms && r.work_ms > 1000 / r.requested_fps)
  if (heavy) {
    out.push(
      t('benchmark.insightCpu', {
        ms: heavy.work_ms!.toFixed(1),
        budget: (1000 / heavy.requested_fps).toFixed(1)
      })
    )
  }
  if (results.length > 0 && out.length === 0) out.push(t('benchmark.insightOk'))
  return out
}

/** Tool: measure camera and detection FPS. */
export function BenchmarkPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const [seconds, setSeconds] = useState('3')
  const control = useSessionControl(variant, 'benchmark', { seconds: Number(seconds) })
  const tel = useTelemetry<BenchTelemetry>('benchmark')
  const running = control.session && ['starting', 'running'].includes(control.session.state)
  const results =
    tel?.results ?? (control.session?.results as StageResult[] | null | undefined) ?? []
  const stages = tel?.stages ?? []
  const maxFps = Math.max(1, ...results.map((r) => Math.max(r.fps, r.requested_fps)))

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-5 p-6">
      {control.dialog}
      <PageHeader
        title={t('pages.benchmark.title')}
        description={t(
          variant === 'single' ? 'benchmark.descriptionSingle' : 'benchmark.description'
        )}
        actions={
          <>
            <Segmented
              value={seconds}
              onChange={setSeconds}
              options={['3', '5', '10'].map((s) => ({ value: s, label: `${s} s` }))}
            />
            {running ? (
              <Button variant="outline" onClick={control.stop}>
                <Square />
                {t('benchmark.stop')}
              </Button>
            ) : (
              <Button onClick={control.start} disabled={control.starting}>
                {control.starting ? <Loader2 className="animate-spin" /> : <Play />}
                {t('benchmark.start')}
              </Button>
            )}
          </>
        }
      />
      {control.session?.state === 'error' && (
        <p className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {control.session.error}
        </p>
      )}

      <Card className="gap-0 py-0">
        <CardHeader className="border-b py-3 [.border-b]:pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Gauge className="size-4 text-primary" />
            {t('benchmark.results')}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 py-4">
          {stages.length === 0 && results.length === 0 && (
            <p className="text-sm text-muted-foreground">{t('benchmark.idle')}</p>
          )}
          {(stages.length ? stages : results.map((r) => r.id)).map((id) => {
            const r = results.find((x) => x.id === id)
            const active = tel?.stage === id
            return (
              <div key={id} className="grid grid-cols-[12rem_1fr_13rem] items-center gap-4">
                <span
                  className={cn(
                    'text-sm',
                    active ? 'text-foreground' : r ? '' : 'text-muted-foreground'
                  )}
                >
                  {t(`benchmark.stages.${id}`)}
                </span>
                <div className="relative h-6 overflow-hidden rounded bg-muted">
                  {r && (
                    <>
                      <div
                        className={cn(
                          'h-full rounded',
                          r.fps >= r.requested_fps * 0.85 ? 'bg-primary/70' : 'bg-warning/70'
                        )}
                        style={{ width: `${(r.fps / maxFps) * 100}%` }}
                      />
                      {/* marker: requested frame rate */}
                      <div
                        className="absolute inset-y-0 w-0.5 bg-foreground/50"
                        style={{ left: `${(r.requested_fps / maxFps) * 100}%` }}
                        title={t('benchmark.requested', { fps: r.requested_fps })}
                      />
                    </>
                  )}
                  {active && (
                    <div
                      className="h-full bg-primary/30 transition-all"
                      style={{ width: `${(tel?.progress ?? 0) * 100}%` }}
                    />
                  )}
                </div>
                <span className="text-right font-mono text-sm tabular-nums">
                  {r ? (
                    <>
                      {r.fps.toFixed(1)} fps
                      <span className="block text-xs text-muted-foreground">
                        {r.work_ms !== null
                          ? t('benchmark.work', { ms: r.work_ms.toFixed(1) })
                          : t('benchmark.frame', {
                              ms: r.frame_ms.toFixed(1),
                              p95: r.frame_ms_p95.toFixed(1)
                            })}
                        {r.pair_offset_ms != null &&
                          ` · ${t('benchmark.pairOffset', { ms: r.pair_offset_ms.toFixed(1) })}`}
                      </span>
                    </>
                  ) : active ? (
                    <Loader2 className="ml-auto size-4 animate-spin text-muted-foreground" />
                  ) : (
                    '–'
                  )}
                </span>
              </div>
            )
          })}
          {results.length > 0 && !running && (
            <div className="mt-2 flex flex-col gap-1.5 border-t pt-3">
              {insights(results, t).map((line) => (
                <p key={line} className="flex gap-2 text-sm text-muted-foreground">
                  <Info className="mt-0.5 size-4 shrink-0 text-primary" />
                  {line}
                </p>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
