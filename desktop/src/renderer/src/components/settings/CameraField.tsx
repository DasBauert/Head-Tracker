import { Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Label } from '@renderer/components/ui/label'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { Slider } from '@renderer/components/ui/slider'
import { Switch } from '@renderer/components/ui/switch'
import type { CameraConfig, CameraRef, Schemas } from '@renderer/lib/api'
import { useCameraModes, useCameras } from '@renderer/lib/queries'
import { ApplyBadge } from './ApplyBadge'

type CameraEntry = Schemas['CameraList']['cameras'][number]

const AUTO = 'auto'

function deviceKey(d: Pick<CameraRef, 'backend' | 'id' | 'path'>): string {
  return `${d.backend}|${d.id}|${d.path ?? ''}`
}

function sameDevice(a: CameraRef, b: Pick<CameraRef, 'backend' | 'id' | 'path'>): boolean {
  if (a.backend !== b.backend) return false
  if (a.path && b.path) return a.path === b.path
  return a.id === b.id
}

const sizeKey = (w: number, h: number): string => `${w}x${h}`

/**
 * Camera selection + capture mode + image parameters for one camera.
 * New device -> resolution/FPS jump to "Auto" (= recommended mode of exactly
 * this camera), so in the normal case one only picks the device.
 */
export function CameraField({
  value,
  onChange,
  otherDevice,
  showApplyHint = true
}: {
  value: CameraConfig
  onChange: (value: CameraConfig) => void
  /** Device of the other camera (dual) - marked as taken there */
  otherDevice?: CameraRef
  /** live/restart legend - unnecessary where every change is applied immediately */
  showApplyHint?: boolean
}): React.JSX.Element {
  const { t } = useTranslation()
  const cameras = useCameras()
  const modes = useCameraModes(value.device)
  const set = (patch: Partial<CameraConfig>): void => onChange({ ...value, ...patch })

  const list: CameraEntry[] = cameras.data?.cameras ?? []
  const current = list.find((c) => sameDevice(value.device, c))

  const chooseDevice = (key: string): void => {
    const cam = list.find((c) => deviceKey(c) === key)
    if (!cam) return
    const device = { backend: cam.backend, id: cam.id, name: cam.name, path: cam.path ?? null }
    if (cam.backend === 'pseyepy' && value.device.backend === 'pseyepy') {
      return set({ device, resolution: null, fps: null })
    }
    // values are in the camera's units: start from its own defaults
    const automatic = cam.backend !== 'pseyepy'
    set({
      device,
      resolution: null,
      fps: null,
      exposure: null,
      gain: null,
      auto_exposure: automatic,
      auto_gain: false,
      auto_white_balance: automatic
    })
  }

  const auto = modes.data?.auto
  const controls = modes.data?.controls
  const chosenSize = value.resolution ? sizeKey(value.resolution[0], value.resolution[1]) : AUTO
  const activeMode = value.resolution
    ? modes.data?.modes.find(
        (m) => m.width === value.resolution![0] && m.height === value.resolution![1]
      )
    : auto
  const fpsOptions = activeMode?.fps ?? []
  const autoFps = fpsOptions.length ? Math.max(...fpsOptions) : null

  return (
    <div className="flex flex-col gap-4">
      {/* device */}
      <div className="grid grid-cols-[7rem_1fr] items-center gap-3">
        <Label className="text-muted-foreground">{t('camera.device')}</Label>
        <Select value={deviceKey(current ?? value.device)} onValueChange={chooseDevice}>
          <SelectTrigger className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {!current && (
              <>
                <SelectItem value={deviceKey(value.device)} disabled>
                  {value.device.name || `${value.device.backend} #${value.device.id}`} —{' '}
                  {t('camera.notConnected')}
                </SelectItem>
                <SelectSeparator />
              </>
            )}
            {cameras.isLoading && (
              <SelectItem value="loading" disabled>
                {t('camera.searching')}
              </SelectItem>
            )}
            {[...new Set(list.map((c) => c.backend_label))].map((label) => (
              <SelectGroup key={label}>
                <SelectLabel>{label}</SelectLabel>
                {list
                  .filter((c) => c.backend_label === label)
                  .map((c) => {
                    const takenByOther = otherDevice ? sameDevice(otherDevice, c) : false
                    return (
                      <SelectItem key={deviceKey(c)} value={deviceKey(c)} disabled={takenByOther}>
                        {c.name}
                        {takenByOther && (
                          <span className="text-muted-foreground">
                            {' '}
                            · {t('camera.usedByOther')}
                          </span>
                        )}
                      </SelectItem>
                    )
                  })}
              </SelectGroup>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* mode */}
      <div className="grid grid-cols-[7rem_1fr_9rem] items-center gap-3">
        <Label className="text-muted-foreground">{t('camera.mode')}</Label>
        <Select
          value={chosenSize}
          onValueChange={(v) => {
            if (v === AUTO) return set({ resolution: null, fps: null })
            const [w, h] = v.split('x').map(Number)
            set({ resolution: [w, h], fps: null })
          }}
        >
          <SelectTrigger className="w-full">
            {modes.isLoading ? (
              <span className="flex items-center gap-2 text-muted-foreground">
                <Loader2 className="size-3.5 animate-spin" />
                {t('camera.queryingModes')}
              </span>
            ) : (
              <SelectValue />
            )}
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={AUTO}>
              {auto
                ? t('camera.autoMode', { size: `${auto.width}×${auto.height}` })
                : t('camera.auto')}
            </SelectItem>
            <SelectSeparator />
            {modes.data?.modes.map((m) => (
              <SelectItem key={sizeKey(m.width, m.height)} value={sizeKey(m.width, m.height)}>
                {m.width}×{m.height}
              </SelectItem>
            ))}
            {/* fixed value the camera does not report (anymore) - show it anyway */}
            {value.resolution &&
              !modes.data?.modes.some((m) => sizeKey(m.width, m.height) === chosenSize) && (
                <SelectItem value={chosenSize}>
                  {value.resolution[0]}×{value.resolution[1]}
                </SelectItem>
              )}
          </SelectContent>
        </Select>
        <Select
          value={value.fps ? String(value.fps) : AUTO}
          onValueChange={(v) => set({ fps: v === AUTO ? null : Number(v) })}
        >
          <SelectTrigger className="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={AUTO}>
              {autoFps ? t('camera.autoFps', { fps: autoFps }) : t('camera.auto')}
            </SelectItem>
            <SelectSeparator />
            {[...new Set([...fpsOptions, ...(value.fps ? [value.fps] : [])])]
              .sort((a, b) => a - b)
              .map((f) => (
                <SelectItem key={f} value={String(f)}>
                  {f} fps
                </SelectItem>
              ))}
          </SelectContent>
        </Select>
      </div>
      {modes.error && <p className="text-xs text-destructive">{modes.error.message}</p>}

      {/* image parameters - exactly what this camera reports, in its own units */}
      {controls?.exposure && (
        <ImageParam
          label={t('camera.exposure')}
          control={controls.exposure}
          value={value.exposure}
          auto={value.auto_exposure ?? false}
          onValue={(exposure) => set({ exposure })}
          onAuto={(auto_exposure) => set({ auto_exposure })}
        />
      )}
      {controls?.gain && (
        <ImageParam
          label={t('camera.gain')}
          control={controls.gain}
          value={value.gain}
          auto={value.auto_gain ?? false}
          onValue={(gain) => set({ gain })}
          onAuto={(auto_gain) => set({ auto_gain })}
        />
      )}
      {controls?.white_balance?.can_auto && (
        <label className="grid grid-cols-[7rem_1fr_auto] items-center gap-3">
          <span className="text-sm font-medium text-muted-foreground">
            {t('camera.whiteBalance')}
          </span>
          <span className="text-xs text-muted-foreground">{t('camera.whiteBalanceHint')}</span>
          <span className="flex items-center gap-2 text-xs text-muted-foreground">
            {t('camera.auto')}
            <Switch
              checked={value.auto_white_balance ?? false}
              onCheckedChange={(auto_white_balance) => set({ auto_white_balance })}
            />
          </span>
        </label>
      )}
      {controls && !controls.exposure && !controls.gain && !controls.white_balance && (
        <p className="text-xs text-muted-foreground">{t('camera.noImageControls')}</p>
      )}
      {showApplyHint && (
        <div className="flex gap-2">
          <ApplyBadge mode="restart" />
          <span className="text-xs text-muted-foreground">{t('camera.restartFields')}</span>
          <span className="mx-1 text-muted-foreground/40">·</span>
          <ApplyBadge mode="live" />
          <span className="text-xs text-muted-foreground">{t('camera.liveFields')}</span>
        </div>
      )}
    </div>
  )
}

/** Slider + auto switch of an image parameter; whatever the camera cannot do is left out. */
function ImageParam({
  label,
  control,
  value: stored,
  auto,
  onValue,
  onAuto
}: {
  label: string
  control: Schemas['Control']
  /** null = camera default */
  value?: number | null
  auto: boolean
  onValue: (v: number) => void
  onAuto: (v: boolean) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const { min, max, step, can_manual: manual, can_auto: canAuto } = control
  const value = Math.min(max, Math.max(min, stored ?? control.default))
  return (
    <div className="grid grid-cols-[7rem_1fr_3rem_6rem] items-center gap-3">
      <Label className="text-muted-foreground">{label}</Label>
      {manual ? (
        <>
          <Slider
            value={[value]}
            min={min}
            max={max}
            step={step}
            disabled={auto && canAuto}
            onValueChange={([v]) => onValue(v)}
          />
          <span className="text-right font-mono text-sm tabular-nums text-muted-foreground">
            {value}
          </span>
        </>
      ) : (
        <span className="col-span-2 text-xs text-muted-foreground">{t('camera.autoOnly')}</span>
      )}
      {canAuto ? (
        <label className="flex items-center justify-end gap-2 text-xs text-muted-foreground">
          {t('camera.auto')}
          <Switch checked={auto} onCheckedChange={onAuto} />
        </label>
      ) : (
        <span />
      )}
    </div>
  )
}
