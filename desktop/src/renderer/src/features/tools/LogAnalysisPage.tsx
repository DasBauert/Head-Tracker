import { useState } from 'react'
import { AlertTriangle, FileSearch, Loader2, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { StatTile } from '@renderer/components/stats/StatTile'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Input } from '@renderer/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { useLogAnalysis, useLogFiles, type LogReport } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

type Report = LogReport

const LATEST = '__latest__'

const fmt = (v: number | null | undefined, digits = 1): string =>
  v === null || v === undefined ? '–' : v.toFixed(digits)

/**
 * Analysis of a position log (one per tracking run): frame gaps (camera/USB
 * stalls), tracking gaps, rejected outliers and - for the IR variant - stray
 * light (more than 3 blobs).
 */
export function LogAnalysisPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t, i18n } = useTranslation()
  const [pathInput, setPathInput] = useState('')
  const [path, setPath] = useState<string | null>(null)
  const logs = useLogFiles(variant)
  const report = useLogAnalysis(variant, path)
  const r = report.data
  const listed = path === null || logs.data?.some((l) => l.path === path)
  const reload = (): void => {
    void logs.refetch()
    void report.refetch()
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.log-analysis.title')}
        description={t('logAnalysis.description')}
        actions={
          <Button variant="outline" onClick={reload} disabled={report.isFetching}>
            {report.isFetching ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            {t('logAnalysis.reload')}
          </Button>
        }
      />

      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          setPath(pathInput.trim() || null)
        }}
      >
        <Select
          value={path === null ? LATEST : listed ? path : ''}
          onValueChange={(v) => {
            setPathInput('')
            setPath(v === LATEST ? null : v)
          }}
        >
          <SelectTrigger className="w-80 shrink-0">
            <SelectValue placeholder={t('logAnalysis.otherFile')} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={LATEST}>{t('logAnalysis.latest')}</SelectItem>
            {logs.data?.map((log) => (
              <SelectItem key={log.path} value={log.path}>
                {new Date(log.modified * 1000).toLocaleString(i18n.language)}
                <span className="text-muted-foreground">
                  {' '}
                  · {(log.size_bytes / 1e6).toFixed(1)} MB
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Input
          value={pathInput}
          onChange={(e) => setPathInput(e.target.value)}
          placeholder={t('logAnalysis.pathPlaceholder')}
          className="min-w-60 flex-1 font-mono text-xs"
        />
        <Button type="submit" variant="secondary">
          <FileSearch />
          {t('logAnalysis.open')}
        </Button>
      </form>

      {report.error && (
        <Notice tone={report.error.status === 404 ? 'warn' : 'bad'} icon={AlertTriangle}>
          {report.error.message}
        </Notice>
      )}
      {report.isLoading && <Loader2 className="size-5 animate-spin text-muted-foreground" />}

      {r && r.empty && (
        <Notice tone="warn" icon={AlertTriangle}>
          {t('logAnalysis.empty')}
        </Notice>
      )}
      {r && !r.empty && (
        <>
          <p className="selectable truncate font-mono text-xs text-muted-foreground">{r.path}</p>
          {r.variant !== variant && (
            <Notice tone="warn" icon={AlertTriangle}>
              {t('logAnalysis.otherVariant', { variant: t(`variants.${r.variant}`) })}
            </Notice>
          )}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
            <StatTile label={t('logAnalysis.frames')} value={r.frames} />
            <StatTile label={t('logAnalysis.duration')} value={fmt(r.duration_s, 0)} unit="s" />
            <StatTile
              label={t('logAnalysis.median')}
              value={fmt(r.median_interval_ms, 2)}
              unit="ms"
            />
            <StatTile label="FPS" value={fmt(r.fps, 0)} />
            <StatTile
              label={t('tracking.detection')}
              value={fmt((r.detection_rate ?? 0) * 100, 1)}
              unit="%"
              tone={
                (r.detection_rate ?? 0) > 0.98
                  ? 'good'
                  : (r.detection_rate ?? 0) > 0.9
                    ? 'warn'
                    : 'bad'
              }
            />
            <StatTile
              label={t('logAnalysis.frameGaps')}
              value={r.frame_gaps_total}
              tone={r.frame_gaps_total ? 'warn' : 'good'}
            />
            <StatTile
              label={t('logAnalysis.trackingGaps')}
              value={r.tracking_gaps_total}
              tone={r.tracking_gaps_total ? 'warn' : 'good'}
              hint={
                r.longest_tracking_gap
                  ? t('logAnalysis.longest', { n: r.longest_tracking_gap })
                  : undefined
              }
            />
            <StatTile
              label={t('logAnalysis.rejected')}
              value={r.rejected}
              tone={r.rejected ? 'warn' : 'good'}
            />
          </div>

          <Card className="gap-3">
            <CardHeader>
              <CardTitle className="text-sm">{t('logAnalysis.timeline')}</CardTitle>
            </CardHeader>
            <CardContent>
              <Timeline report={r} />
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <ListCard
              title={t('logAnalysis.frameGapsTitle')}
              hint={t('logAnalysis.frameGapsHint')}
              total={r.frame_gaps_total}
              rows={r.frame_gaps.map((g) => [
                t('logAnalysis.row', { n: g.row }),
                `${g.interval_ms.toFixed(1)} ms`
              ])}
            />
            <ListCard
              title={t('logAnalysis.trackingGapsTitle')}
              hint={
                variant === 'dual' && r.missing_a !== undefined
                  ? t('logAnalysis.missingAB', { a: r.missing_a, b: r.missing_b })
                  : t('logAnalysis.trackingGapsHint')
              }
              total={r.tracking_gaps_total}
              rows={r.tracking_gaps.map((g) => [
                g.start === g.end
                  ? t('logAnalysis.row', { n: g.start })
                  : t('logAnalysis.rows', { a: g.start, b: g.end }),
                t('logAnalysis.nFrames', { count: g.frames })
              ])}
            />
            {r.extra_blobs && (
              <ListCard
                title={t('logAnalysis.extraTitle')}
                hint={t('logAnalysis.extraHint')}
                total={r.extra_blobs_total ?? 0}
                rows={r.extra_blobs.map((e) => [
                  t('logAnalysis.row', { n: e.row }),
                  `${e.n_points} · ${e.areas}`
                ])}
              />
            )}
          </div>
        </>
      )}
    </div>
  )
}

/** Frame intervals (line, stutter as spikes) and detection rate (area below). */
function Timeline({ report }: { report: Report }): React.JSX.Element {
  const { t } = useTranslation()
  const points = report.timeline
  const median = report.median_interval_ms ?? 0
  const W = 1000
  const H = 140
  const maxIv = Math.max(median * 4, ...points.map((p) => p.interval_ms ?? 0))
  const x = (i: number): number => (points.length > 1 ? (i / (points.length - 1)) * W : 0)
  const y = (v: number): number => H - (v / maxIv) * H
  const line = points
    .map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.interval_ms ?? 0).toFixed(1)}`)
    .join('')
  const missing = points.map((p, i) => ({ i, miss: 1 - p.detected })).filter((p) => p.miss > 0)

  return (
    <div className="flex flex-col gap-2">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-36 w-full">
        {missing.map(({ i, miss }) => (
          <rect
            key={i}
            x={x(i) - W / points.length / 2}
            width={Math.max(W / points.length, 1.5)}
            y={0}
            height={H}
            className="fill-destructive"
            opacity={0.15 + miss * 0.5}
          />
        ))}
        <line
          x1={0}
          x2={W}
          y1={y(median * 2)}
          y2={y(median * 2)}
          className="stroke-warning"
          strokeDasharray="6 6"
          vectorEffect="non-scaling-stroke"
        />
        <path
          d={line}
          fill="none"
          className="stroke-primary"
          strokeWidth={1.2}
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-primary" />{' '}
          {t('logAnalysis.legendInterval', { max: maxIv.toFixed(0) })}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t border-dashed border-warning" />{' '}
          {t('logAnalysis.legendThreshold')}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 bg-destructive/50" /> {t('logAnalysis.legendLost')}
        </span>
      </div>
    </div>
  )
}

function ListCard({
  title,
  hint,
  total,
  rows
}: {
  title: string
  hint: string
  total: number
  rows: [string, string][]
}): React.JSX.Element {
  const { t } = useTranslation()
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="flex items-center justify-between text-sm">
          {title}
          <span className="font-mono text-muted-foreground">{total}</span>
        </CardTitle>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </CardHeader>
      <CardContent>
        {rows.length ? (
          <div className="max-h-64 overflow-y-auto">
            {rows.map(([a, b], i) => (
              <div
                key={i}
                className="selectable flex justify-between gap-3 border-b py-1 font-mono text-xs last:border-0"
              >
                <span className="text-muted-foreground">{a}</span>
                <span className="truncate">{b}</span>
              </div>
            ))}
            {total > rows.length && (
              <p className="pt-2 text-xs text-muted-foreground">
                {t('logAnalysis.more', { n: total - rows.length })}
              </p>
            )}
          </div>
        ) : (
          <p className="text-sm text-success">{t('logAnalysis.noneFound')}</p>
        )}
      </CardContent>
    </Card>
  )
}
