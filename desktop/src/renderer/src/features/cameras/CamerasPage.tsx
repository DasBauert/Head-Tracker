import { useState } from 'react'
import { ArrowLeftRight, Link2, Loader2, MonitorPlay } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { CameraView } from '@renderer/components/camera/CameraView'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { CameraField } from '@renderer/components/settings/CameraField'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger
} from '@renderer/components/ui/alert-dialog'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Switch } from '@renderer/components/ui/switch'
import type { CameraConfig } from '@renderer/lib/api'
import { usePreview } from '@renderer/lib/usePreview'
import { Tooltip, TooltipContent, TooltipTrigger } from '@renderer/components/ui/tooltip'
import { useLiveSetting } from '@renderer/lib/useLiveSetting'
import { useSwapCameras, type SessionStatus } from '@renderer/lib/queries'
import { usePageText } from '@renderer/i18n/usePageText'
import type { Variant } from '@renderer/nav'
import { CameraLibraryCard } from './CameraLibraryCard'

const IMAGE_KEYS = ['exposure', 'gain', 'auto_exposure', 'auto_gain', 'auto_white_balance'] as const

/**
 * Setup step 1: pick and adjust the cameras, with live image. Every change
 * takes effect immediately (exposure/gain live, device/mode reopens the cameras
 * automatically) - no saving needed.
 */
export function CamerasPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const text = usePageText(variant, 'cameras')
  const preview = usePreview(variant)
  const [camA, setCamA] = useLiveSetting('dual', 'camera_a')
  const [camB, setCamB] = useLiveSetting('dual', 'camera_b')
  const [camSingle, setCamSingle] = useLiveSetting('single', 'camera')
  const swap = useSwapCameras()
  const [linked, setLinked] = useState(false)

  const cameras =
    variant === 'dual'
      ? [
          { role: 'a', title: t('cameras.cameraA'), value: camA, set: setCamA, other: camB },
          { role: 'b', title: t('cameras.cameraB'), value: camB, set: setCamB, other: camA }
        ]
      : [
          {
            role: '0',
            title: t('cameras.camera'),
            value: camSingle,
            set: setCamSingle,
            other: undefined
          }
        ]

  // coupled: transfer one camera's image parameters to the other
  const change = (index: number, next: CameraConfig): void => {
    const cam = cameras[index]
    cam.set(next)
    const other = cameras[1 - index]
    if (variant !== 'dual' || !linked || !other?.value || !cam.value) return
    // values are in the camera's units: only meaningful between cameras of one kind
    if (next.device !== cam.value.device) return
    if (next.device?.backend !== other.value.device?.backend) return
    const imageChanged = IMAGE_KEYS.some((k) => next[k] !== cam.value![k])
    if (imageChanged) {
      const patch = Object.fromEntries(IMAGE_KEYS.map((k) => [k, next[k]]))
      other.set({ ...other.value, ...patch })
    }
  }

  const doSwap = (): void =>
    swap.mutate(undefined, {
      onSuccess: () => toast.success(t('cameras.swapped')),
      onError: (err) => toast.error(err.message)
    })

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={text.title}
        description={t(`cameras.description_${variant}`)}
        actions={
          variant === 'dual' && (
            <>
              <Tooltip>
                <TooltipTrigger asChild>
                  <label className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Link2 className="size-4" />
                    {t('cameras.linkImage')}
                    <Switch checked={linked} onCheckedChange={setLinked} />
                  </label>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs">{t('cameras.linkImageHint')}</TooltipContent>
              </Tooltip>
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="outline" disabled={swap.isPending}>
                    {swap.isPending ? <Loader2 className="animate-spin" /> : <ArrowLeftRight />}
                    {t('cameras.swap')}
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>{t('cameras.swapTitle')}</AlertDialogTitle>
                    <AlertDialogDescription>{t('cameras.swapBody')}</AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
                    <AlertDialogAction onClick={doSwap}>
                      {t('cameras.swapConfirm')}
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            </>
          )
        }
      />

      {preview.blockedBy && (
        <BlockedNotice session={preview.blockedBy} onTakeOver={preview.takeOver} />
      )}
      {preview.session && preview.session.kind !== 'preview' && (
        <p className="text-sm text-muted-foreground">
          {t('cameras.sharedWith', { label: preview.session.label })}
        </p>
      )}

      {preview.session?.warnings.map((warning) => (
        <p key={warning} className="text-sm text-warning">
          {warning}
        </p>
      ))}

      <div
        className={
          variant === 'dual' ? 'grid grid-cols-1 gap-5 xl:grid-cols-2' : 'mx-auto w-full max-w-3xl'
        }
      >
        {cameras.map((cam, i) => {
          const mode = preview.session?.modes[cam.role]
          return (
            <Card key={cam.role} className="gap-0 overflow-hidden py-0">
              <CardHeader className="border-b py-3 [.border-b]:pb-3">
                <CardTitle className="flex items-center gap-2 text-sm">
                  {cam.title}
                  {cam.value?.device.name && (
                    <span className="font-normal text-muted-foreground">
                      · {cam.value.device.name}
                    </span>
                  )}
                </CardTitle>
              </CardHeader>
              <div className="bg-black">
                {mode && preview.session ? (
                  <CameraView
                    role={cam.role}
                    width={mode.width}
                    height={mode.height}
                    sessionKey={preview.session.started_at}
                    className="rounded-none border-0"
                    badge={
                      <span className="font-mono text-white/70">
                        {(preview.session.fps[cam.role] ?? 0).toFixed(0)} / {mode.fps} fps
                      </span>
                    }
                  />
                ) : (
                  <div className="flex aspect-[4/3] items-center justify-center text-muted-foreground">
                    {preview.blockedBy ? (
                      <MonitorPlay className="size-6" />
                    ) : (
                      <Loader2 className="size-5 animate-spin" />
                    )}
                  </div>
                )}
              </div>
              <CardContent className="py-5">
                {cam.value ? (
                  <CameraField
                    value={cam.value}
                    otherDevice={cam.other?.device}
                    showApplyHint={false}
                    onChange={(next) => change(i, next)}
                  />
                ) : (
                  <Loader2 className="size-4 animate-spin text-muted-foreground" />
                )}
              </CardContent>
            </Card>
          )
        })}
      </div>
      <CameraLibraryCard />
    </div>
  )
}

function BlockedNotice({
  session,
  onTakeOver
}: {
  session: SessionStatus
  onTakeOver: () => void
}): React.JSX.Element {
  const { t } = useTranslation()
  return (
    <div className="flex items-center gap-3 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
      <span className="flex-1">
        {t('cameras.blocked', { label: session.label, variant: t(`variants.${session.variant}`) })}
      </span>
      <Button size="sm" variant="outline" onClick={onTakeOver}>
        {t('cameras.takeOver', { label: session.label })}
      </Button>
    </div>
  )
}
