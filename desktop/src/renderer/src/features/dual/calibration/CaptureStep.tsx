import { useState } from 'react'
import { Calculator, Camera, Check, Eraser, Loader2, Lock, RotateCcw, Undo2, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { CameraView } from '@renderer/components/camera/CameraView'
import { NumberInput } from '@renderer/components/settings/NumberInput'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Switch } from '@renderer/components/ui/switch'
import {
  useSessionAction,
  useSettings,
  useSettingsSchema,
  useUpdateSettings,
  type SessionStatus
} from '@renderer/lib/queries'
import { numberError, type JsonSchema } from '@renderer/lib/schema'
import { useTelemetry } from '@renderer/lib/telemetry'
import { cn } from '@renderer/lib/utils'

interface CalibrationResult {
  rms: number
  quality: 'good' | 'ok' | 'poor'
  samples: number
  focal_px?: number
  baseline_cm?: number
  /** stereo: captures in which camera B numbered the symmetric board from the other end */
  reordered?: number
  /** reprojection error per capture, in capture order */
  per_view?: { id: number; error: number }[]
}

/** Captures shown with their error (the worst ones). */
const WORST_SHOWN = 5

interface CalibrateTelemetry {
  step: string
  roles: string[]
  board: { size: [number, number]; square_cm: number }
  detected: Record<string, number[][] | null>
  samples: number
  min_samples: number
  outlines: Record<string, number[][][]>
  sample_ids: number[]
  coverage: Record<string, number>
  auto: boolean
  /** why automatic capture waits; null without a board or with auto off */
  auto_state: 'moving' | 'same_pose' | 'ready' | null
  result: CalibrationResult | null
}

const CORNERS: JsonSchema = { type: 'integer', minimum: 2 }
const SQUARE: JsonSchema = { type: 'number', exclusiveMinimum: 0 }

const QUALITY_STYLE = {
  good: 'bg-success/15 text-success',
  ok: 'bg-warning/15 text-warning',
  poor: 'bg-destructive/15 text-destructive'
}

/** Steps 1-3: collect checkerboard captures, compute, apply. */
export function CaptureStep({
  step,
  session,
  onApplied
}: {
  step: 'intrinsic_a' | 'intrinsic_b' | 'stereo'
  session: SessionStatus | null
  onApplied: () => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const tel = useTelemetry<CalibrateTelemetry>('calibrate')
  const live = tel && tel.step === step ? tel : null
  const act = useSessionAction()
  const roles = step === 'stereo' ? ['a', 'b'] : [step === 'intrinsic_a' ? 'a' : 'b']

  const run = (action: string, payload: Record<string, unknown> = {}, ok?: string): void =>
    act.mutate(
      { action, payload },
      {
        onSuccess: () => {
          if (ok) toast.success(ok)
          if (action === 'apply') onApplied()
        },
        onError: (err) => toast.error(err.message)
      }
    )

  const enough = live ? live.samples >= live.min_samples : false
  const result = live?.result ?? null
  const [highlight, setHighlight] = useState<number | null>(null)
  const worst = [...(result?.per_view ?? [])]
    .sort((x, y) => y.error - x.error)
    .slice(0, WORST_SHOWN)
  const remove = (ids: number[]): void => {
    setHighlight(null)
    run('remove', { ids })
  }

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_22rem]">
      <div
        className={cn(
          'grid gap-4',
          roles.length === 2 ? 'grid-cols-1 lg:grid-cols-2' : 'mx-auto w-full max-w-3xl'
        )}
      >
        {roles.map((role) => {
          const mode = session?.modes[role]
          const corners = live?.detected[role] ?? null
          return mode && session ? (
            <CameraView
              key={role}
              role={role}
              width={mode.width}
              height={mode.height}
              sessionKey={session.started_at}
              label={t('tracking.camera', { role: role.toUpperCase() })}
              badge={
                <span
                  className={cn(
                    'rounded px-1.5 py-0.5 font-medium',
                    corners ? 'bg-success/20 text-success' : 'bg-black/40 text-white/60'
                  )}
                >
                  {corners ? t('calibration.boardFound') : t('calibration.noBoard')}
                </span>
              }
            >
              <BoardOverlay
                width={mode.width}
                outlines={live?.outlines[role] ?? []}
                highlighted={highlight === null ? -1 : (live?.sample_ids.indexOf(highlight) ?? -1)}
                corners={corners}
              />
            </CameraView>
          ) : (
            <div
              key={role}
              className="flex aspect-[4/3] items-center justify-center rounded-lg border bg-card"
            >
              <Loader2 className="size-5 animate-spin text-muted-foreground" />
            </div>
          )
        })}
      </div>

      <Card className="h-fit gap-0 py-0">
        <CardHeader className="border-b py-3 [.border-b]:pb-3">
          <CardTitle className="text-sm">{t(`calibration.steps.${step}`)}</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 py-4">
          <p className="text-xs leading-relaxed text-muted-foreground">
            {t(`calibration.howto.${step}`)}
          </p>
          <BoardFields step={step} locked={(live?.samples ?? 0) > 0} onReset={() => run('clear')} />

          {/* progress */}
          <div className="flex flex-col gap-1.5">
            <div className="flex justify-between text-xs">
              <span className="text-muted-foreground">{t('calibration.captures')}</span>
              <span className="font-mono tabular-nums">
                {live?.samples ?? 0} / {live?.min_samples ?? '–'}
              </span>
            </div>
            <Bar value={live ? Math.min(1, live.samples / live.min_samples) : 0} done={enough} />
          </div>
          {roles.map((role) => (
            <div key={role} className="flex flex-col gap-1.5">
              <div className="flex justify-between text-xs">
                <span className="text-muted-foreground">
                  {t('calibration.coverage', { role: role.toUpperCase() })}
                </span>
                <span className="font-mono tabular-nums">
                  {Math.round((live?.coverage[role] ?? 0) * 100)}%
                </span>
              </div>
              <Bar value={live?.coverage[role] ?? 0} done={(live?.coverage[role] ?? 0) >= 0.75} />
            </div>
          ))}

          <div className="flex flex-col gap-1">
            <label className="flex items-center justify-between text-sm">
              {t('calibration.autoCapture')}
              <Switch
                checked={live?.auto ?? true}
                onCheckedChange={(enabled) => run('set_auto', { enabled })}
              />
            </label>
            {live?.auto && (
              <p
                className={cn(
                  'text-xs',
                  live.auto_state === 'ready' ? 'text-success' : 'text-muted-foreground'
                )}
              >
                {t(`calibration.autoState.${live.auto_state ?? 'noBoard'}`)}
              </p>
            )}
          </div>
          <div className="grid grid-cols-3 gap-2">
            <Button variant="outline" size="sm" onClick={() => run('capture')}>
              <Camera />
              {t('calibration.capture')}
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={!live?.samples}
              onClick={() => run('undo')}
            >
              <Undo2 />
              {t('zones.undo')}
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={!live?.samples}
              onClick={() => run('clear')}
            >
              <Eraser />
              {t('zones.clear')}
            </Button>
          </div>

          <Button disabled={!enough || act.isPending} onClick={() => run('compute')}>
            {act.isPending && act.variables?.action === 'compute' ? (
              <Loader2 className="animate-spin" />
            ) : (
              <Calculator />
            )}
            {t('calibration.compute')}
          </Button>

          {result && (
            <div className="flex flex-col gap-3 rounded-lg border bg-background/50 p-3">
              <div className="flex items-center justify-between">
                <span className="text-xs text-muted-foreground">{t('calibration.rms')}</span>
                <span
                  className={cn(
                    'rounded px-2 py-0.5 font-mono text-sm',
                    QUALITY_STYLE[result.quality]
                  )}
                >
                  {result.rms.toFixed(3)} px · {t(`calibration.quality.${result.quality}`)}
                </span>
              </div>
              {result.focal_px !== undefined && (
                <Row label={t('calibration.focal')} value={`${result.focal_px.toFixed(1)} px`} />
              )}
              {result.baseline_cm !== undefined && (
                <Row
                  label={t('calibration.baseline')}
                  value={`${result.baseline_cm.toFixed(1)} cm`}
                />
              )}
              <p className="text-xs text-muted-foreground">
                {t(`calibration.qualityHint.${result.quality}`)}
              </p>
              {!!result.reordered && (
                <p className="text-xs text-muted-foreground">
                  {t('calibration.reordered', { count: result.reordered })}
                </p>
              )}
              {worst.length > 0 && (
                <div className="flex flex-col gap-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted-foreground">
                      {t('calibration.worstCaptures')}
                    </span>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7"
                      disabled={act.isPending || result.samples <= (live?.min_samples ?? 0)}
                      title={t('calibration.removeWorstHint')}
                      onClick={() => remove([worst[0].id])}
                    >
                      <X />
                      {t('calibration.removeWorst')}
                    </Button>
                  </div>
                  {worst.map((v) => (
                    <div
                      key={v.id}
                      className="flex items-center gap-2 text-xs"
                      onMouseEnter={() => setHighlight(v.id)}
                      onMouseLeave={() => setHighlight(null)}
                    >
                      <span className="w-8 font-mono text-muted-foreground">#{v.id}</span>
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
                        <div
                          className={cn(
                            'h-full rounded-full',
                            v.error > 2 * result.rms ? 'bg-warning' : 'bg-primary/70'
                          )}
                          style={{ width: `${Math.min(100, (v.error / worst[0].error) * 100)}%` }}
                        />
                      </div>
                      <span className="w-14 text-right font-mono tabular-nums">
                        {v.error.toFixed(2)} px
                      </span>
                      <button
                        type="button"
                        className="text-muted-foreground hover:text-foreground disabled:opacity-40"
                        title={t('calibration.removeCapture')}
                        disabled={act.isPending}
                        onClick={() => remove([v.id])}
                      >
                        <X className="size-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
              <Button
                onClick={() => run('apply', {}, t('calibration.applied'))}
                disabled={act.isPending}
              >
                <Check />
                {t('calibration.apply')}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

/** Size of the board this step uses. Locked from the first capture on: one calibration, one board. */
function BoardFields({
  step,
  locked,
  onReset
}: {
  step: 'intrinsic_a' | 'intrinsic_b' | 'stereo'
  locked: boolean
  onReset: () => void
}): React.JSX.Element | null {
  const { t } = useTranslation()
  const settings = useSettings('dual')
  const schema = useSettingsSchema('dual')
  const update = useUpdateSettings('dual')
  const sizeKey = step === 'stereo' ? 'extrinsic_checkerboard_size' : 'checkerboard_size'
  const squareKey =
    step === 'stereo' ? 'extrinsic_checkerboard_square_cm' : 'checkerboard_square_cm'
  if (!settings.data) return null
  const [cols, rows] = settings.data[sizeKey]
  const square = settings.data[squareKey]
  const properties = (schema.data as JsonSchema | undefined)?.properties
  const defaultSize = properties?.[sizeKey]?.default as [number, number] | undefined
  const defaultSquare = properties?.[squareKey]?.default as number | undefined

  const save = (changes: Record<string, unknown>): void =>
    update.mutate(changes, { onError: (err) => toast.error(err.message) })
  const setCorners = (index: 0 | 1, value: number | null): void => {
    if (value === null || numberError(CORNERS, value)) return
    save({ [sizeKey]: index === 0 ? [value, rows] : [cols, value] })
  }
  const isDefault =
    defaultSize?.[0] === cols && defaultSize?.[1] === rows && defaultSquare === square

  return (
    <div className="flex flex-col gap-3 rounded-lg border bg-background/50 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-xs font-medium">
          {locked && <Lock className="size-3 text-muted-foreground" />}
          {t('calibration.boardTitle')}
        </span>
        <Button
          variant="ghost"
          size="sm"
          className="h-7"
          title={t('calibration.boardResetHint')}
          disabled={(isDefault && !locked) || !defaultSize || defaultSquare === undefined}
          onClick={() => {
            onReset()
            if (!isDefault) save({ [sizeKey]: defaultSize, [squareKey]: defaultSquare })
          }}
        >
          <RotateCcw />
          {t('calibration.boardReset')}
        </Button>
      </div>
      <div className="grid grid-cols-3 gap-2">
        <BoardField label={t('calibration.boardCols')}>
          <NumberInput
            schema={CORNERS}
            value={cols}
            disabled={locked}
            onChange={(v) => setCorners(0, v)}
          />
        </BoardField>
        <BoardField label={t('calibration.boardRows')}>
          <NumberInput
            schema={CORNERS}
            value={rows}
            disabled={locked}
            onChange={(v) => setCorners(1, v)}
          />
        </BoardField>
        <BoardField label={t('calibration.boardSquare')}>
          <NumberInput
            schema={SQUARE}
            value={square}
            disabled={locked}
            onChange={(v) => {
              if (v !== null && !numberError(SQUARE, v)) save({ [squareKey]: v })
            }}
          />
        </BoardField>
      </div>
      {cols === rows ? (
        <p className="text-xs text-warning">{t('calibration.boardSameCount')}</p>
      ) : (
        step === 'stereo' &&
        (cols + rows) % 2 === 0 && (
          <p className="text-xs text-muted-foreground">{t('calibration.boardSymmetric')}</p>
        )
      )}
      <p className="text-xs text-muted-foreground">
        {t(locked ? 'calibration.boardLocked' : 'calibration.boardHint')}
      </p>
    </div>
  )
}

function BoardField({
  label,
  children
}: {
  label: string
  children: React.ReactNode
}): React.JSX.Element {
  return (
    <label className="flex flex-col justify-between gap-1 text-xs text-muted-foreground">
      {label}
      {children}
    </label>
  )
}

function Row({ label, value }: { label: string; value: string }): React.JSX.Element {
  return (
    <div className="flex justify-between text-xs">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-mono">{value}</span>
    </div>
  )
}

function Bar({ value, done }: { value: number; done: boolean }): React.JSX.Element {
  return (
    <div className="h-1.5 overflow-hidden rounded-full bg-muted">
      <div
        className={cn('h-full rounded-full transition-all', done ? 'bg-success' : 'bg-primary')}
        style={{ width: `${Math.round(value * 100)}%` }}
      />
    </div>
  )
}

/** Board positions already captured (faint, a highlighted one in amber) + currently detected corners. */
function BoardOverlay({
  width,
  outlines,
  highlighted,
  corners
}: {
  width: number
  outlines: number[][][]
  highlighted: number
  corners: number[][] | null
}): React.JSX.Element {
  const stroke = width / 320
  return (
    <>
      {outlines.map((o, i) => (
        <polygon
          key={i}
          points={o.map((p) => p.join(',')).join(' ')}
          fill={i === highlighted ? '#f59e0b' : '#22d3ee'}
          fillOpacity={i === highlighted ? 0.3 : 0.08}
          stroke={i === highlighted ? '#f59e0b' : '#22d3ee'}
          strokeOpacity={i === highlighted ? 1 : 0.5}
          strokeWidth={i === highlighted ? stroke * 2 : stroke}
        />
      ))}
      {corners?.map((p, i) => (
        <circle
          key={i}
          cx={p[0]}
          cy={p[1]}
          r={stroke * 2.5}
          fill={i === 0 ? '#ef4444' : '#22c55e'}
        />
      ))}
    </>
  )
}
