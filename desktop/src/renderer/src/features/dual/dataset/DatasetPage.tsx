import { useEffect, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Database,
  Loader2,
  Play,
  Shuffle,
  Square,
  Trash2
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query'

import { CameraView } from '@renderer/components/camera/CameraView'
import { StillImage } from '@renderer/components/camera/StillImage'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { StatTile } from '@renderer/components/stats/StatTile'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useApi, unwrap, type ApiError, type Schemas } from '@renderer/lib/api'
import { useBackend } from '@renderer/lib/backend'
import { useTelemetry } from '@renderer/lib/telemetry'
import { useSessionControl } from '@renderer/lib/useSessionControl'
import { cn } from '@renderer/lib/utils'

type Vec = number[] | null

interface CollectTelemetry {
  preview: boolean
  saved: number
  pending: number
  valid: boolean
  blobs: Record<string, { a: Vec; b: Vec }>
  eye_px: Record<string, Vec> | null
  yaw_deg: number | null
}

const statsKey = ['dataset-stats'] as const

/** Tool: collect and review training data. */
export function DatasetPage(): React.JSX.Element {
  const { t } = useTranslation()
  const [tab, setTab] = useState<'collect' | 'inspect'>('collect')
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.dataset.title')}
        description={t('dataset.description')}
        actions={
          <Segmented
            value={tab}
            onChange={setTab}
            options={[
              { value: 'collect', label: t('dataset.collect') },
              { value: 'inspect', label: t('dataset.inspect') }
            ]}
          />
        }
      />
      {tab === 'collect' ? <Collect /> : <Inspect />}
    </div>
  )
}

function useStats(refetchMs: number | false): UseQueryResult<Schemas['DatasetStats'], ApiError> {
  const api = useApi()
  return useQuery({
    queryKey: statsKey,
    refetchInterval: refetchMs,
    queryFn: async () => unwrap(await api.GET('/api/dual/dataset/stats'))
  })
}

function Collect(): React.JSX.Element {
  const { t } = useTranslation()
  const [mode, setMode] = useState<'preview' | 'record'>('preview')
  const control = useSessionControl('dual', 'collect_dataset', { preview: mode === 'preview' })
  const tel = useTelemetry<CollectTelemetry>('collect_dataset')
  const session = control.session
  const running = session?.state === 'running'
  const live = running ? tel : null
  const stats = useStats(running && mode === 'record' ? 2000 : false)

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_22rem]">
      {control.dialog}
      <div className="flex flex-col gap-3">
        {session?.state === 'error' && (
          <p className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            {session.error}
          </p>
        )}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {(['a', 'b'] as const).map((role) => {
            const m = session?.modes[role]
            if (!m || !session || session.state !== 'running')
              return (
                <div
                  key={role}
                  className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card text-sm text-muted-foreground"
                >
                  {control.starting ? (
                    <Loader2 className="size-5 animate-spin" />
                  ) : (
                    t('dataset.notRunning')
                  )}
                </div>
              )
            const r = m.width / 70
            const b = live?.blobs[role]
            const eye = live?.eye_px?.[role]
            return (
              <CameraView
                key={role}
                role={role}
                width={m.width}
                height={m.height}
                sessionKey={session.started_at}
                label={t('tracking.camera', { role: role.toUpperCase() })}
                badge={
                  live?.preview ? (
                    <span className="rounded bg-warning/20 px-1.5 py-0.5 text-warning">
                      {t('dataset.previewBadge')}
                    </span>
                  ) : undefined
                }
              >
                {b?.a && (
                  <circle
                    cx={b.a[0]}
                    cy={b.a[1]}
                    r={r}
                    fill="none"
                    stroke="#ef4444"
                    strokeWidth={r / 4}
                  />
                )}
                {b?.b && (
                  <circle
                    cx={b.b[0]}
                    cy={b.b[1]}
                    r={r * 0.8}
                    fill="none"
                    stroke="#3b82f6"
                    strokeWidth={r / 4}
                  />
                )}
                {eye && <Crosshair x={eye[0]} y={eye[1]} size={r} />}
              </CameraView>
            )
          })}
        </div>
      </div>

      <Card className="h-fit gap-0 py-0">
        <CardHeader className="border-b py-3 [.border-b]:pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Database className="size-4 text-primary" />
            {t('dataset.collect')}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 py-4">
          <Segmented
            value={mode}
            onChange={setMode}
            options={[
              { value: 'preview', label: t('dataset.modePreview') },
              { value: 'record', label: t('dataset.modeRecord') }
            ]}
          />
          <p className="text-xs leading-relaxed text-muted-foreground">
            {mode === 'preview' ? t('dataset.previewHint') : t('dataset.recordHint')}
          </p>
          {running ? (
            <Button variant="outline" onClick={control.stop}>
              <Square />
              {t('dataset.stop')}
            </Button>
          ) : (
            <Button onClick={control.start} disabled={control.starting}>
              {control.starting ? <Loader2 className="animate-spin" /> : <Play />}
              {mode === 'preview' ? t('dataset.startPreview') : t('dataset.startRecord')}
            </Button>
          )}
          {live && (
            <div className="grid grid-cols-2 gap-2">
              <StatTile
                label={t('dataset.labelState')}
                value={live.valid ? t('dataset.valid') : t('dataset.invalid')}
                tone={live.valid ? 'good' : 'warn'}
                className="col-span-2"
              />
              {!live.preview && <StatTile label={t('dataset.savedNow')} value={live.saved} />}
              {!live.preview && (
                <StatTile label={t('dataset.pending')} value={live.pending} tone="muted" />
              )}
            </div>
          )}
          {stats.data && (
            <p className="text-xs text-muted-foreground">
              {t('dataset.totals', {
                total: stats.data.total,
                sessions: stats.data.sessions,
                mb: stats.data.size_mb
              })}
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function Crosshair({ x, y, size }: { x: number; y: number; size: number }): React.JSX.Element {
  return (
    <g stroke="#22c55e" strokeWidth={size / 4}>
      <circle cx={x} cy={y} r={size * 0.7} fill="none" />
      <line x1={x - size * 1.3} y1={y} x2={x + size * 1.3} y2={y} />
      <line x1={x} y1={y - size * 1.3} x2={x} y2={y + size * 1.3} />
    </g>
  )
}

function Inspect(): React.JSX.Element {
  const { t } = useTranslation()
  const api = useApi()
  const { url } = useBackend()
  const queryClient = useQueryClient()
  const stats = useStats(false)
  const [cam, setCam] = useState<'all' | 'camA' | 'camB'>('all')
  const [seed, setSeed] = useState<number | null>(null)
  const [index, setIndex] = useState(0)

  const item = useQuery({
    queryKey: ['dataset-item', cam, seed, index],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/dual/dataset/items', {
          params: {
            query: {
              cam: cam === 'all' ? undefined : cam,
              offset: index,
              limit: 1,
              seed: seed ?? undefined
            }
          }
        })
      ),
    placeholderData: (prev) => prev
  })
  const total = item.data?.total ?? 0
  const row = item.data?.items[0]

  const remove = useMutation({
    mutationFn: async () => {
      unwrap(
        await api.DELETE('/api/dual/dataset/items/{cam}/{filename}', {
          params: { path: { cam: row!.cam, filename: row!.filename } }
        })
      )
    },
    onSuccess: () => {
      toast.success(t('dataset.deleted'))
      void queryClient.invalidateQueries({ queryKey: ['dataset-item'] })
      void queryClient.invalidateQueries({ queryKey: statsKey })
    }
  })

  // arrow keys: next/previous
  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if ((e.target as HTMLElement).tagName === 'INPUT') return
      if (e.key === 'ArrowRight') setIndex((i) => Math.min(i + 1, Math.max(total - 1, 0)))
      if (e.key === 'ArrowLeft') setIndex((i) => Math.max(i - 1, 0))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [total])

  const num = (k: string): number | null => (row && row[k] !== '' ? Number(row[k]) : null)
  const overlay = row && (
    <>
      {num('marker_x_px') !== null && (
        <circle
          cx={num('marker_x_px')!}
          cy={num('marker_y_px')!}
          r={8}
          fill="none"
          stroke="#ef4444"
          strokeWidth={2}
        />
      )}
      {num('marker2_x_px') !== null && (
        <circle
          cx={num('marker2_x_px')!}
          cy={num('marker2_y_px')!}
          r={6}
          fill="none"
          stroke="#3b82f6"
          strokeWidth={2}
        />
      )}
      <Crosshair x={num('x_px')!} y={num('y_px')!} size={9} />
    </>
  )

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          value={cam}
          onChange={(c) => {
            setCam(c)
            setIndex(0)
          }}
          options={[
            { value: 'all', label: t('dataset.allCams') },
            { value: 'camA', label: t('tracking.camera', { role: 'A' }) },
            { value: 'camB', label: t('tracking.camera', { role: 'B' }) }
          ]}
        />
        <Button
          variant={seed !== null ? 'secondary' : 'outline'}
          size="sm"
          onClick={() => {
            setSeed(seed === null ? Math.floor(Math.random() * 1e9) : null)
            setIndex(0)
          }}
        >
          <Shuffle />
          {seed !== null ? t('dataset.randomOn') : t('dataset.randomOff')}
        </Button>
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="outline"
            size="icon"
            disabled={index === 0}
            onClick={() => setIndex(index - 1)}
          >
            <ChevronLeft />
          </Button>
          <span className="min-w-24 text-center font-mono text-sm tabular-nums">
            {total ? `${index + 1} / ${total}` : '0 / 0'}
          </span>
          <Button
            variant="outline"
            size="icon"
            disabled={index >= total - 1}
            onClick={() => setIndex(index + 1)}
          >
            <ChevronRight />
          </Button>
        </div>
      </div>

      {!row ? (
        <Card className="items-center border-dashed py-14 text-sm text-muted-foreground">
          {item.isLoading ? <Loader2 className="size-5 animate-spin" /> : t('dataset.empty')}
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <StillImage
              src={`${url}/api/dual/dataset/image/raw/${row.cam}/${row.filename}`}
              label={t('dataset.raw')}
            >
              {overlay}
            </StillImage>
            <StillImage
              src={`${url}/api/dual/dataset/image/images/${row.cam}/${row.filename}`}
              label={t('dataset.processed')}
            >
              {overlay}
            </StillImage>
          </div>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-xs text-muted-foreground">
            <span className="selectable font-mono">
              {row.cam}/{row.filename}
            </span>
            <span>{t('dataset.depth', { cm: Number(row.depth_cm).toFixed(0) })}</span>
            {row.yaw_deg !== '' && <span>Yaw {Number(row.yaw_deg).toFixed(0)}°</span>}
            <span>{t('dataset.area', { px: row.area_px })}</span>
            <span className={cn('ml-auto')}>{t('dataset.keysHint')}</span>
            <Button
              variant="ghost"
              size="sm"
              className="text-destructive"
              disabled={remove.isPending}
              onClick={() => remove.mutate()}
            >
              <Trash2 />
              {t('dataset.delete')}
            </Button>
          </div>
        </>
      )}
      {stats.data && (
        <p className="text-xs text-muted-foreground">
          {t('dataset.totals', {
            total: stats.data.total,
            sessions: stats.data.sessions,
            mb: stats.data.size_mb
          })}{' '}
          · <span className="selectable font-mono">{stats.data.path}</span>
        </p>
      )}
    </div>
  )
}
