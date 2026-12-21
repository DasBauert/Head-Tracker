import { useState } from 'react'
import { ArrowRight, CheckCircle2, Loader2, MousePointerClick, XCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { CameraView } from '@renderer/components/camera/CameraView'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { NumberInput } from '@renderer/components/settings/NumberInput'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Label } from '@renderer/components/ui/label'
import { Slider } from '@renderer/components/ui/slider'
import { useApi, unwrap } from '@renderer/lib/api'
import { useDetections } from '@renderer/lib/useDetections'
import { useLiveSetting } from '@renderer/lib/useLiveSetting'
import { usePreview } from '@renderer/lib/usePreview'
import { cn } from '@renderer/lib/utils'
import { HueWheel } from './HueWheel'

type Marker = 'a' | 'b'
type Hsv = [number, number, number]

const MARKER_COLOR = { a: '#ef4444', b: '#3b82f6' } // like the overlay in tracking
const CHANNELS = [
  { index: 1, label: 'S', max: 255 },
  { index: 2, label: 'V', max: 255 }
] as const

/**
 * Setup step 3: colour thresholds of both markers. Clicking the marker in the
 * camera image measures its colour and sets the threshold; the masks next to
 * it show live what is detected.
 */
export function MarkerColorsPage(): React.JSX.Element {
  const { t } = useTranslation()
  const api = useApi()
  const preview = usePreview('dual')
  const detections = useDetections()
  const [useTwo, setUseTwo] = useLiveSetting('dual', 'use_two_markers')
  const [picked, setMarker] = useState<Marker>('a')
  const marker: Marker = useTwo === false ? 'a' : picked
  const sfx = marker === 'a' ? '' : '_b'

  const [lower, setLower] = useLiveSetting('dual', `hsv_lower${sfx}` as 'hsv_lower')
  const [upper, setUpper] = useLiveSetting('dual', `hsv_upper${sfx}` as 'hsv_upper')
  const [minArea, setMinArea] = useLiveSetting('dual', `min_blob_area${sfx}` as 'min_blob_area')
  const [maxArea, setMaxArea] = useLiveSetting('dual', `max_blob_area${sfx}` as 'max_blob_area')
  const [sampling, setSampling] = useState(false)

  const pick = async (role: string, x: number, y: number): Promise<void> => {
    setSampling(true)
    try {
      const r = unwrap(
        await api.POST('/api/dual/sample-hsv', {
          body: { role, x: Math.round(x), y: Math.round(y) }
        })
      )
      setLower(r.lower as Hsv)
      setUpper(r.upper as Hsv)
      toast.success(
        t('markerColors.picked', {
          marker: marker.toUpperCase(),
          hsv: `${r.hsv[0] * 2}° / ${r.hsv[1]} / ${r.hsv[2]}`
        })
      )
    } catch (err) {
      toast.error(String((err as Error).message))
    } finally {
      setSampling(false)
    }
  }

  const setChannel = (index: number, [lo, hi]: number[]): void => {
    if (!lower || !upper) return
    const nl = [...lower] as Hsv
    const nu = [...upper] as Hsv
    nl[index] = lo
    nu[index] = hi
    if (lo !== lower[index]) setLower(nl)
    if (hi !== upper[index]) setUpper(nu)
  }

  const session = preview.session
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.marker-colors.title')}
        description={t('markerColors.description')}
        actions={
          useTwo !== false && (
            <Segmented
              value={marker}
              onChange={setMarker}
              options={(['a', 'b'] as const).map((m) => ({
                value: m,
                label: (
                  <>
                    <span className="size-2 rounded-full" style={{ background: MARKER_COLOR[m] }} />
                    {t(`markerColors.marker_${m}`)}
                  </>
                )
              }))}
            />
          )
        }
      />

      <MarkerCount useTwo={useTwo !== false} onChange={setUseTwo} />

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_20rem]">
        {/* cameras: raw image on the left (clickable), mask of the chosen marker on the right */}
        <div className="flex flex-col gap-4">
          {(['a', 'b'] as const).map((role) => {
            const mode = session?.modes[role]
            const blob = detections?.[role]?.[marker] ?? null
            return (
              <div key={role} className="grid grid-cols-2 gap-3">
                {mode && session ? (
                  <>
                    <CameraView
                      role={role}
                      width={mode.width}
                      height={mode.height}
                      sessionKey={session.started_at}
                      label={t('tracking.camera', { role: role.toUpperCase() })}
                      cursor={sampling ? 'progress' : 'crosshair'}
                      onImagePointerDown={(p) => !sampling && pick(role, p.x, p.y)}
                    >
                      {blob && (
                        <circle
                          cx={blob[0]}
                          cy={blob[1]}
                          r={Math.max(mode.width, mode.height) / 50}
                          fill="none"
                          stroke={MARKER_COLOR[marker]}
                          strokeWidth={Math.max(mode.width, mode.height) / 200}
                        />
                      )}
                    </CameraView>
                    <CameraView
                      role={role}
                      width={mode.width}
                      height={mode.height}
                      sessionKey={session.started_at}
                      view={marker === 'a' ? 'mask_a' : 'mask_b'}
                      fps={15}
                      label={t('markerColors.mask')}
                      badge={<DetectionBadge blob={blob} />}
                    />
                  </>
                ) : (
                  <div className="col-span-2 flex aspect-[8/3] items-center justify-center rounded-lg border bg-card">
                    <Loader2 className="size-5 animate-spin text-muted-foreground" />
                  </div>
                )}
              </div>
            )
          })}
        </div>

        {/* sliders */}
        <Card className="h-fit gap-0 py-0">
          <CardHeader className="border-b py-3 [.border-b]:pb-3">
            <CardTitle className="flex items-center gap-2 text-sm">
              <span
                className="size-2.5 rounded-full"
                style={{ background: MARKER_COLOR[marker] }}
              />
              {t(`markerColors.marker_${marker}`)}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-5 py-5">
            <p className="flex gap-2 text-xs text-muted-foreground">
              <MousePointerClick className="size-4 shrink-0 text-primary" />
              {t('markerColors.clickHint')}
            </p>
            {lower && upper && (
              <HueWheel
                lower={lower[0]}
                upper={upper[0]}
                onChange={(lo, hi) => setChannel(0, [lo, hi])}
              />
            )}
            {lower &&
              upper &&
              CHANNELS.map(({ index, label, max }) => (
                <div key={index} className="flex flex-col gap-2">
                  <div className="flex items-center justify-between text-xs">
                    <Label className="text-muted-foreground">{label}</Label>
                    <span className="font-mono tabular-nums text-muted-foreground">
                      {lower[index]} – {upper[index]}
                    </span>
                  </div>
                  <Slider
                    min={0}
                    max={max}
                    step={1}
                    minStepsBetweenThumbs={0}
                    value={[lower[index], upper[index]]}
                    onValueChange={(v) => setChannel(index, v)}
                  />
                </div>
              ))}
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <Label className="text-xs text-muted-foreground">{t('markerColors.minArea')}</Label>
                <NumberInput
                  schema={{ type: 'integer', minimum: 0 }}
                  value={minArea ?? null}
                  onChange={(v) => v !== null && setMinArea(v)}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label className="text-xs text-muted-foreground">{t('markerColors.maxArea')}</Label>
                <NumberInput
                  schema={{ type: 'integer', minimum: 1 }}
                  value={maxArea ?? null}
                  onChange={(v) => v !== null && setMaxArea(v)}
                />
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

/** One or two markers; one marker gives no head rotation and needs a target point instead. */
function MarkerCount({
  useTwo,
  onChange
}: {
  useTwo: boolean
  onChange: (useTwo: boolean) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const [estimate] = useLiveSetting('dual', 'estimate_eye_position')
  const [target, saveTarget] = useLiveSetting('dual', 'target_point_cm', 250)
  // a new target point only counts once all three values are there
  const [draft, setDraft] = useState<(number | null)[]>([null, null, null])
  const values: (number | null)[] = target ?? draft
  const showTarget = !useTwo && estimate !== false

  return (
    <Card className="py-4">
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Label>{t('markerColors.markerCount')}</Label>
          <Segmented
            value={useTwo ? 'two' : 'one'}
            onChange={(v) => onChange(v === 'two')}
            options={[
              { value: 'one', label: t('markerColors.oneMarker') },
              { value: 'two', label: t('markerColors.twoMarkers') }
            ]}
          />
          <span className="text-xs text-muted-foreground">
            {t(useTwo ? 'markerColors.twoHint' : 'markerColors.oneHint')}
          </span>
        </div>
        {showTarget && (
          <div className="flex flex-wrap items-center gap-3">
            <Label>{t('markerColors.target')}</Label>
            {['X', 'Y', 'Z'].map((axis, i) => (
              <label key={axis} className="flex items-center gap-1.5 text-xs text-muted-foreground">
                {axis}
                <NumberInput
                  className="h-8 w-20"
                  nullable
                  schema={{ type: 'number' }}
                  value={values[i]}
                  invalid={values[i] === null}
                  onChange={(v) => {
                    const next = [...values]
                    next[i] = v
                    setDraft(next)
                    if (next.every((n) => n !== null)) saveTarget(next as [number, number, number])
                  }}
                />
              </label>
            ))}
            <span className="text-xs text-muted-foreground">cm</span>
            <Button asChild size="sm" variant="outline" className="h-8">
              <Link to="/dual/measure">
                {t('markerColors.targetMeasure')}
                <ArrowRight />
              </Link>
            </Button>
            <p className={cn('w-full text-xs', target ? 'text-muted-foreground' : 'text-warning')}>
              {t(target ? 'markerColors.targetHint' : 'markerColors.targetMissing')}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function DetectionBadge({ blob }: { blob: number[] | null }): React.JSX.Element {
  const { t } = useTranslation()
  return (
    <span
      className={cn(
        'flex items-center gap-1 rounded px-1.5 py-0.5 font-medium',
        blob ? 'bg-success/20 text-success' : 'bg-destructive/20 text-destructive'
      )}
    >
      {blob ? <CheckCircle2 className="size-3" /> : <XCircle className="size-3" />}
      {blob ? t('markerColors.found', { area: Math.round(blob[2]) }) : t('markerColors.notFound')}
    </span>
  )
}
