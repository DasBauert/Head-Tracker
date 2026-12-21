import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, Loader2, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Scene3D } from '@renderer/components/scene/Scene3D'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Notice } from '@renderer/components/ui-extra/Notice'
import type { ImagePoint } from '@renderer/components/camera/CameraView'
import {
  useCalibrationStatus,
  useGeometry,
  useSaveScreens,
  useScreens,
  useUnityExport,
  useUnityStatus,
  type ScreenLayout
} from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'
import { newPointId, newScreen, pointLabel, type Vec3 } from './layout'
import { PointsCard } from './PointsCard'
import { ScreenCard } from './ScreenCard'
import { UnityCard } from './UnityCard'
import { CaptureCameras } from './CaptureCameras'
import { CapturePanel } from './CapturePanel'
import { useScreenCapture, type CaptureSource } from './useScreenCapture'

const SAVE_DELAY_MS = 350

/**
 * Screens & Unity: measure the monitors' corners, enter their size, fine-tune
 * them in 3D - and set up the head-tracking scene in a linked Unity project.
 * Works for any number and arrangement of screens.
 */
export function ScreensPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const query = useScreens(variant)
  const save = useSaveScreens(variant)
  const geometry = useGeometry(variant === 'dual')
  const unity = useUnityStatus(variant).data
  const reexport = useUnityExport(variant)
  const calibration = useCalibrationStatus()
  const canClick = variant === 'dual' && Boolean(calibration.data?.stereo)
  const [source, setSource] = useState<CaptureSource>('marker')
  const capture = useScreenCapture(variant)

  // edits go into a draft that is saved shortly after the last change
  const [draft, setDraft] = useState<ScreenLayout | null>(null)
  const edits = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [highlight, setHighlight] = useState<string | null>(null)
  const [autoUpdate, setAutoUpdate] = useState(true)
  const layout = draft ?? query.data?.layout ?? null
  const solved = query.data

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current)
    },
    []
  )

  const update = (next: ScreenLayout): void => {
    setDraft(next)
    const version = ++edits.current
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      save.mutate(next, {
        onSuccess: () => {
          if (edits.current === version) setDraft(null)
          // keep the linked Unity project current (an open editor picks it up on its next refresh)
          if (autoUpdate && unity?.exported && unity.project_ok && !reexport.isPending)
            reexport.mutate({ setup_scene: false })
        },
        onError: (err) => toast.error(t('screens.saveFailed'), { description: err.message })
      })
    }, SAVE_DELAY_MS)
  }

  const usedBy = useMemo(() => {
    const out: Record<string, string[]> = {}
    for (const s of layout?.screens ?? [])
      for (const p of Object.values(s.corners ?? {})) if (p) (out[p] ??= []).push(s.name)
    return out
  }, [layout])

  if (query.isError)
    return (
      <div className="mx-auto flex max-w-[96rem] flex-col gap-5 p-6">
        <PageHeader title={t('pages.screens.title')} description={t('screens.description')} />
        <Notice tone="bad" icon={AlertTriangle}>
          {t('screens.loadFailed', { error: query.error.message })}
        </Notice>
      </div>
    )
  if (query.isLoading || !layout)
    return <Loader2 className="m-6 size-5 animate-spin text-muted-foreground" />

  const points = layout.points ?? []
  const screens = layout.screens ?? []
  const setPoints = (next: ScreenLayout['points']): void => {
    // deleted points also leave the screens' corners
    const ids = new Set(next?.map((p) => p.id))
    update({
      ...layout,
      points: next,
      screens: screens.map((s) => ({
        ...s,
        corners: Object.fromEntries(
          Object.entries(s.corners ?? {}).filter(([, p]) => p && ids.has(p))
        )
      }))
    })
  }
  const setScreens = (next: ScreenLayout['screens']): void => update({ ...layout, screens: next })
  const addPoint = (position: Vec3): string => {
    const id = newPointId(points)
    update({ ...layout, points: [...points, { id, name: '', position_cm: position }] })
    setHighlight(id)
    return id
  }
  const pick = async (role: string, p: ImagePoint): Promise<void> => {
    if (!canClick) return
    const r = await capture.click(role, p)
    if (!r) return // the other camera is still to be clicked
    if (r.position) addPoint(r.position.map((x) => Math.round(x * 10) / 10) as Vec3)
    else toast.error(r.error ?? t('measure.failed'))
  }
  const placed = solved?.screens.filter((s) => s.ok).length ?? 0

  return (
    <div className="mx-auto flex max-w-[96rem] flex-col gap-5 p-6">
      {capture.dialog}
      <PageHeader title={t('pages.screens.title')} description={t('screens.description')} />
      {solved?.warnings.map((w) => (
        <Notice key={w} tone="warn" icon={AlertTriangle}>
          {w}
        </Notice>
      ))}

      {/* row 1: what you measure with (cameras) next to what was measured (points) */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_30rem]">
        <div className="flex flex-col gap-3">
          <CaptureCameras
            variant={variant}
            capture={capture}
            source={variant === 'dual' ? source : 'marker'}
            onPick={(role, p) => void pick(role, p)}
          />
          <CapturePanel
            variant={variant}
            capture={capture}
            source={variant === 'dual' ? source : 'marker'}
            onSourceChange={setSource}
            canClick={canClick}
            onAdd={addPoint}
            onHighlight={setHighlight}
          />
        </div>
        {/* the points scroll inside their card, which is as high as the cameras */}
        <div className="relative">
          <PointsCard
            points={points}
            usedBy={usedBy}
            onAdd={addPoint}
            onChange={setPoints}
            highlight={highlight}
            onHighlight={setHighlight}
            className="xl:absolute xl:inset-0"
          />
        </div>
      </div>

      {/* row 2 fits the window: the 3D view (shrinks if needed) next to the screens, so every
          change can be checked in 3D right away */}
      <div className="grid grid-cols-1 gap-5 xl:h-[calc(100vh-6.5rem)] xl:min-h-[36rem] xl:grid-cols-[1fr_30rem]">
        <div className="flex min-h-0 flex-col gap-3">
          <div className="h-[28rem] overflow-hidden rounded-lg border xl:h-auto xl:min-h-[14rem] xl:flex-1">
            <Scene3D
              geometry={variant === 'dual' ? geometry.data : null}
              tracking={capture.head ? { eye: capture.head } : undefined}
              screens={{
                screens: solved?.screens ?? [],
                selected,
                points: [
                  ...points.map((p, i) => ({
                    position: p.position_cm,
                    label: pointLabel(i),
                    highlight: highlight === p.id
                  })),
                  ...(capture.live ? [{ position: capture.live, highlight: true }] : [])
                ]
              }}
            />
          </div>
          <p className="text-xs text-muted-foreground">{t('screens.legend')}</p>
          <UnityCard
            variant={variant}
            link={layout.unity ?? { project_path: '', scene_path: '', editor_path: '' }}
            autoUpdate={autoUpdate}
            onAutoUpdate={setAutoUpdate}
            onChange={(link) => update({ ...layout, unity: link })}
            canExport={placed > 0}
          />
        </div>

        <Card className="max-h-[48rem] gap-0 py-0 xl:max-h-none xl:min-h-0">
          <CardHeader className="flex flex-row items-center justify-between border-b py-2 [.border-b]:pb-2">
            <CardTitle className="text-sm">
              {t('screens.screens', { placed, total: screens.length })}
            </CardTitle>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                const s = newScreen(screens)
                setScreens([...screens, s])
                setSelected(s.id)
              }}
            >
              <Plus />
              {t('screens.addScreen')}
            </Button>
          </CardHeader>
          <CardContent className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto py-4">
            {screens.length === 0 && (
              <p className="text-xs text-muted-foreground">{t('screens.noScreens')}</p>
            )}
            {screens.map((s, i) => (
              <ScreenCard
                key={s.id}
                index={i}
                spec={s}
                solved={solved?.screens.find((x) => x.id === s.id)}
                screens={screens}
                points={points}
                selected={selected === s.id}
                onSelect={() => setSelected(s.id)}
                onChange={(next) => setScreens(screens.map((x) => (x.id === s.id ? next : x)))}
                onDelete={() =>
                  setScreens(
                    screens
                      .filter((x) => x.id !== s.id)
                      .map((x) => (x.attach?.screen === s.id ? { ...x, attach: null } : x))
                  )
                }
              />
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
