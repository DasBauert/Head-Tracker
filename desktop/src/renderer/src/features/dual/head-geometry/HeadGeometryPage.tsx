import { useEffect, useRef, useState } from 'react'
import { Check, Loader2, Play, RotateCcw, ScanFace, SkipForward, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { CameraView } from '@renderer/components/camera/CameraView'
import type { Vec3 } from '@renderer/components/scene/axisViews'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useBackend } from '@renderer/lib/backend'
import {
  useSession,
  useSessionAction,
  useSettings,
  useStartSession,
  useStopSession,
  type SessionStatus
} from '@renderer/lib/queries'
import { useTelemetry } from '@renderer/lib/telemetry'
import { useLiveSetting } from '@renderer/lib/useLiveSetting'
import { usePreview } from '@renderer/lib/usePreview'
import { cn } from '@renderer/lib/utils'
import { HeadGeometryEditor } from './HeadGeometryEditor'

type Vec = number[] | null

interface Capture {
  /** unique per capture: part of the still image URL (no cached image of an earlier run) */
  id: string
  offset_b: Vec
  eye_px: Record<string, number[]>
  eye_offset: Vec
  skipped: boolean
}

interface HeadTelemetry {
  count: number
  captures: Capture[]
  phase: 'capturing' | 'clicking'
  blobs: Record<string, { a: Vec; b: Vec }>
  message: string | null
  marker_b_offset: Vec
  marker_b_spread_cm: number | null
  eye_offset: Vec
  eye_spread_cm: number | null
  current: { marker_b_offset: number[]; eye_offset: number[] }
}

const fmt = (v: Vec): string => (v ? v.map((x) => x.toFixed(1)).join(' / ') : '–')

/**
 * Setup step 5: offset of marker B and the eyes relative to marker A. The person
 * looks straight at camera A, captures run automatically, then click the eyes in
 * the still images. The editor below shows the result and allows corrections.
 */
export function HeadGeometryPage(): React.JSX.Element {
  const { t } = useTranslation()
  const preview = usePreview('dual')
  const sessionQuery = useSession()
  const start = useStartSession()
  const stop = useStopSession()
  const act = useSessionAction()
  const tel = useTelemetry<HeadTelemetry>('head_geometry')
  const [countdown, setCountdown] = useState<number | null>(null)
  const settings = useSettings('dual').data

  const current = sessionQuery.data
  const measuring =
    current?.kind === 'head_geometry' && current.state !== 'stopped' ? current : null
  const live = measuring?.state === 'running' ? tel : null
  const session: SessionStatus | null = measuring ?? preview.session
  const [savedB, saveB] = useLiveSetting('dual', 'marker_b_local_offset_cm', 250)
  const [savedTracked, saveTracked] = useLiveSetting('dual', 'marker_to_eye_offset_cm', 250)
  // the running measurement if it has values, otherwise what is saved
  const shownB = (live?.marker_b_offset ?? savedB ?? [0, 0, 0]) as Vec3
  const shownTracked = (live?.eye_offset ?? savedTracked ?? [0, 0, 0]) as Vec3
  const showB = settings?.use_two_markers !== false
  const showTracked = settings?.estimate_eye_position !== false

  // countdown, then start the measurement (time to align with camera A)
  const { mutate: startMutate } = start
  useEffect(() => {
    if (countdown === null) return
    const timer = setTimeout(() => {
      if (countdown > 1) {
        setCountdown(countdown - 1)
        return
      }
      setCountdown(null)
      startMutate({ variant: 'dual', kind: 'head_geometry', params: { count: 3 }, replace: true })
    }, 1000)
    return () => clearTimeout(timer)
  }, [countdown, startMutate])

  // stop the measurement when leaving the page
  const latest = useRef(measuring)
  useEffect(() => {
    latest.current = measuring
  })
  const { mutate: stopMutate } = stop
  useEffect(
    () => () => {
      if (latest.current) stopMutate()
    },
    [stopMutate]
  )

  const run = (action: string, payload: Record<string, unknown> = {}, onDone?: () => void): void =>
    act.mutate(
      { action, payload },
      {
        onSuccess: () => onDone?.(),
        onError: (err) => toast.error(err.message)
      }
    )

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.head-geometry.title')}
        description={t(showB ? 'head.description' : 'head.descriptionOne')}
      />

      {measuring?.state === 'error' && (
        <p className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {measuring.error}
        </p>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
        <div className="flex flex-col gap-4">
          {live?.phase === 'clicking' ? (
            <EyeClicking
              tel={live}
              onClick={(capture, role, x, y) => run('eye_click', { capture, role, x, y })}
              onSkip={(capture) => run('skip', { capture })}
            />
          ) : (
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
                const blobs = live?.blobs[role]
                const r = mode.width / 60
                return (
                  <CameraView
                    key={role}
                    role={role}
                    width={mode.width}
                    height={mode.height}
                    sessionKey={session.started_at}
                    label={t('tracking.camera', { role: role.toUpperCase() })}
                  >
                    {blobs?.a && (
                      <circle
                        cx={blobs.a[0]}
                        cy={blobs.a[1]}
                        r={r}
                        fill="none"
                        stroke="#ef4444"
                        strokeWidth={r / 4}
                      />
                    )}
                    {blobs?.b && (
                      <circle
                        cx={blobs.b[0]}
                        cy={blobs.b[1]}
                        r={r * 0.8}
                        fill="none"
                        stroke="#3b82f6"
                        strokeWidth={r / 4}
                      />
                    )}
                  </CameraView>
                )
              })}
            </div>
          )}
        </div>

        <div className="flex h-fit flex-col gap-4">
          <Card className="gap-0 py-0">
            <CardHeader className="border-b py-3 [.border-b]:pb-3">
              <CardTitle className="flex items-center gap-2 text-sm">
                <ScanFace className="size-4 text-primary" />
                {t('head.panelTitle')}
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4 py-4">
              <ol className="flex list-decimal flex-col gap-1.5 pl-4 text-xs leading-relaxed text-muted-foreground">
                <li>{t(showB ? 'head.step1' : 'head.step1One')}</li>
                <li>{t(showB ? 'head.step2' : 'head.step2One')}</li>
                <li>{t('head.step3')}</li>
              </ol>

              {!measuring && preview.session?.kind === 'track' && (
                <p className="text-xs text-warning">{t('head.stopsTracking')}</p>
              )}
              {!measuring || measuring.state === 'error' ? (
                <Button
                  onClick={() => setCountdown(3)}
                  disabled={countdown !== null || start.isPending}
                >
                  {countdown !== null ? <span className="font-mono">{countdown}</span> : <Play />}
                  {countdown !== null ? t('head.getReady') : t('head.start')}
                </Button>
              ) : live?.phase !== 'clicking' ? (
                <div className="flex flex-col gap-2">
                  <div className="flex justify-between text-xs">
                    <span className="text-muted-foreground">{t('calibration.captures')}</span>
                    <span className="font-mono">
                      {live?.captures.length ?? 0} / {live?.count ?? 3}
                    </span>
                  </div>
                  <p
                    className={cn(
                      'text-xs',
                      live?.message ? 'text-warning' : 'text-muted-foreground'
                    )}
                  >
                    {live?.message ?? t('head.capturing')}
                  </p>
                </div>
              ) : null}

              {live && live.captures.length > 0 && (
                <div className="flex flex-col gap-2 rounded-md bg-background/50 p-2.5 font-mono text-xs">
                  <div className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1">
                    {showB && (
                      <>
                        <span className="font-sans text-muted-foreground">{t('head.markerB')}</span>
                        <span>{fmt(live.marker_b_offset)}</span>
                        <span className="font-sans text-muted-foreground/60">
                          {t('head.current')}
                        </span>
                        <span className="text-muted-foreground">
                          {fmt(live.current.marker_b_offset)}
                        </span>
                      </>
                    )}
                    <span className="font-sans text-muted-foreground">{t('head.eye')}</span>
                    <span>{fmt(live.eye_offset)}</span>
                    <span className="font-sans text-muted-foreground/60">{t('head.current')}</span>
                    <span className="text-muted-foreground">{fmt(live.current.eye_offset)}</span>
                  </div>
                  {(live.marker_b_spread_cm ?? 0) > 1 && (
                    <p className="font-sans text-warning">
                      {t('head.spread', { cm: live.marker_b_spread_cm })}
                    </p>
                  )}
                  <p className="font-sans text-muted-foreground">{t('head.axesHint')}</p>
                </div>
              )}

              {live?.phase === 'clicking' && (
                <div className="flex flex-col gap-2">
                  <Button
                    onClick={() =>
                      // back to the preview: the editor shows the saved values and can be edited
                      run('apply', {}, () => {
                        toast.success(t('head.applied'))
                        stopMutate()
                      })
                    }
                    disabled={!live.marker_b_offset && !live.eye_offset}
                  >
                    <Check />
                    {t(
                      !showB
                        ? 'head.applyEye'
                        : live.eye_offset
                          ? 'head.applyBoth'
                          : 'head.applyMarkerB'
                    )}
                  </Button>
                  <Button variant="outline" onClick={() => run('restart')}>
                    <RotateCcw />
                    {t('head.restart')}
                  </Button>
                </div>
              )}

              {measuring && measuring.state !== 'error' && (
                <Button variant="ghost" onClick={() => stopMutate()}>
                  <X />
                  {t('common.cancel')}
                </Button>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      <HeadGeometryEditor
        markerB={showB ? shownB : null}
        tracked={showTracked ? shownTracked : null}
        status={t(
          live?.marker_b_offset || live?.eye_offset
            ? 'head.positionsMeasured'
            : 'head.positionsSaved'
        )}
        onChangeB={measuring ? undefined : (p) => saveB(p as never)}
        onChangeTracked={measuring ? undefined : (p) => saveTracked(p as never)}
      />
    </div>
  )
}

/** Both still images per capture: click the eye centre in A and B. */
function EyeClicking({
  tel,
  onClick,
  onSkip
}: {
  tel: HeadTelemetry
  onClick: (capture: number, role: string, x: number, y: number) => void
  onSkip: (capture: number) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const { url } = useBackend()
  const [size, setSize] = useState<Record<string, [number, number]>>({})
  const open = tel.captures.findIndex((c) => !c.eye_offset && !c.skipped)

  return (
    <div className="flex flex-col gap-4">
      <p className="rounded-md border border-primary/40 bg-primary/10 px-3 py-2 text-sm text-primary">
        {open >= 0
          ? t('head.clickEye', { n: open + 1, count: tel.captures.length })
          : t('head.allClicked')}
      </p>
      {tel.captures.map((cap, i) => (
        <div
          key={cap.id}
          className={cn(
            'flex flex-col gap-2 rounded-lg border p-3',
            i === open && 'border-primary/50'
          )}
        >
          <div className="flex items-center gap-2 text-sm">
            <span className="font-medium">{t('head.capture', { n: i + 1 })}</span>
            <span className="flex-1 font-mono text-xs text-muted-foreground">
              {cap.skipped
                ? t('head.skipped')
                : cap.eye_offset
                  ? `${t('head.eye')}: ${fmt(cap.eye_offset)}`
                  : ''}
            </span>
            {!cap.eye_offset && !cap.skipped && (
              <Button size="sm" variant="ghost" onClick={() => onSkip(i)}>
                <SkipForward />
                {t('head.skip')}
              </Button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            {(['a', 'b'] as const).map((role) => {
              const key = `${i}_${role}`
              const src = `${url}/api/session/snapshot/${key}?capture=${cap.id}`
              const [w, h] = size[cap.id + role] ?? [640, 480]
              const p = cap.eye_px[role]
              return (
                <div key={role} className="relative">
                  {/* determine the size of the still image once (clicks in image pixels) */}
                  <img
                    src={src}
                    alt=""
                    className="hidden"
                    onLoad={(e) => {
                      // read the values immediately - currentTarget is already null in the state updater
                      const dims: [number, number] = [
                        e.currentTarget.naturalWidth,
                        e.currentTarget.naturalHeight
                      ]
                      setSize((prev) => ({ ...prev, [cap.id + role]: dims }))
                    }}
                  />
                  <CameraView
                    role={role}
                    width={w}
                    height={h}
                    sessionKey={`${cap.id}_${role}`}
                    src={src}
                    label={t('tracking.camera', { role: role.toUpperCase() })}
                    onImagePick={(pt) => onClick(i, role, pt.x, pt.y)}
                  >
                    {p && (
                      <g stroke="#22c55e" strokeWidth={w / 300}>
                        <circle cx={p[0]} cy={p[1]} r={w / 90} fill="none" />
                        <line x1={p[0] - w / 50} y1={p[1]} x2={p[0] + w / 50} y2={p[1]} />
                        <line x1={p[0]} y1={p[1] - w / 50} x2={p[0]} y2={p[1] + w / 50} />
                      </g>
                    )}
                  </CameraView>
                </div>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}
