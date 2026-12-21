import { AlertTriangle, ChevronDown, ChevronRight, Monitor, Trash2, XCircle } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Badge } from '@renderer/components/ui/badge'
import { Button } from '@renderer/components/ui/button'
import { Input } from '@renderer/components/ui/input'
import { Label } from '@renderer/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import type { ScreenLayout, ScreensState } from '@renderer/lib/queries'
import { cn } from '@renderer/lib/utils'
import { Num, Vec3Fields } from './fields'
import { pointLabel, type Vec3 } from './layout'

type Spec = ScreenLayout['screens'][number]
type Solved = ScreensState['screens'][number]
type Corner = 'tl' | 'tr' | 'bl' | 'br'
type Attach = NonNullable<Spec['attach']>
type Edge = NonNullable<Attach['edge']>

const NONE = '__none'
const CORNERS: Corner[] = ['tl', 'tr', 'bl', 'br']
const EDGES: Edge[] = ['left', 'right', 'top', 'bottom']
const ASPECTS: [number, number][] = [
  [16, 9],
  [16, 10],
  [21, 9],
  [32, 9],
  [4, 3],
  [5, 4],
  [3, 2],
  [9, 16],
  [10, 16]
]

export function ScreenCard({
  index,
  spec,
  solved,
  screens,
  points,
  selected,
  onSelect,
  onChange,
  onDelete
}: {
  index: number
  spec: Spec
  solved: Solved | undefined
  screens: Spec[]
  points: ScreenLayout['points']
  selected: boolean
  onSelect: () => void
  onChange: (spec: Spec) => void
  onDelete: () => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const [open, setOpen] = useState(true)
  const set = (patch: Partial<Spec>): void => onChange({ ...spec, ...patch })
  const corners = spec.corners ?? {}
  const aspect = (spec.aspect ?? [16, 9]) as [number, number]
  const aspectValue = `${aspect[0]}:${aspect[1]}`
  const nCorners = Object.keys(corners).length
  const others = screens.filter((s) => s.id !== spec.id)
  // screens this one can attach to: not itself and none that (indirectly) hangs on it
  const hangsOnThis = (s: Spec): boolean => {
    const seen = new Set<string>()
    for (let cur: Spec | undefined = s; cur?.attach && !seen.has(cur.id);) {
      seen.add(cur.id)
      if (cur.attach.screen === spec.id) return true
      cur = screens.find((x) => x.id === cur!.attach!.screen)
    }
    return false
  }
  const targets = others.filter((s) => !hangsOnThis(s))
  const attach = spec.attach ?? null
  const target = attach ? screens.find((s) => s.id === attach.screen) : undefined

  const setCorner = (corner: Corner, pointId: string): void => {
    const next = { ...corners }
    if (pointId === NONE) delete next[corner]
    else {
      // one point per corner: free it from the other corner first
      for (const c of CORNERS) if (next[c] === pointId) delete next[c]
      next[corner] = pointId
    }
    set({ corners: next })
  }

  return (
    <div
      className={cn(
        'flex flex-col gap-3 rounded-lg border p-3',
        selected ? 'border-violet-400/70 bg-violet-400/5' : 'bg-card'
      )}
      onClick={onSelect}
    >
      <div className="flex items-center gap-2">
        <button
          className="text-muted-foreground hover:text-foreground"
          onClick={(e) => {
            e.stopPropagation()
            setOpen(!open)
          }}
        >
          {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        </button>
        <Monitor className="size-4 text-violet-400" />
        <span className="font-mono text-xs font-semibold text-violet-400">{index + 1}</span>
        <Input
          value={spec.name}
          className="h-7 flex-1 text-xs"
          onChange={(e) => set({ name: e.target.value })}
        />
        {solved?.ok ? (
          <Badge variant="secondary" className="text-[10px]">
            {t(`screens.method.${solved.method}`)}
          </Badge>
        ) : (
          <Badge variant="destructive" className="text-[10px]">
            {t('screens.notPlaced')}
          </Badge>
        )}
        <Button
          size="icon"
          variant="ghost"
          className="size-7"
          title={t('screens.deleteScreen')}
          onClick={(e) => {
            e.stopPropagation()
            onDelete()
          }}
        >
          <Trash2 />
        </Button>
      </div>

      {solved?.error && (
        <Notice tone="bad" icon={XCircle} className="text-xs">
          {solved.error}
        </Notice>
      )}
      {solved?.warnings.map((w) => (
        <Notice key={w} tone="warn" icon={AlertTriangle} className="text-xs">
          {w}
        </Notice>
      ))}

      {open && (
        <>
          {/* size */}
          <div className="grid grid-cols-[1fr_1fr_1fr] gap-2">
            <Num
              label={t('screens.diagonal')}
              value={spec.diagonal_in ?? 24}
              schema={{ type: 'number', minimum: 1, maximum: 500 }}
              onChange={(v) => set({ diagonal_in: v })}
            />
            <div className="flex flex-col gap-1">
              <Label className="text-[11px] font-normal text-muted-foreground">
                {t('screens.aspect')}
              </Label>
              <Select
                value={aspectValue}
                onValueChange={(v) => set({ aspect: v.split(':').map(Number) as [number, number] })}
              >
                <SelectTrigger size="sm" className="h-8 w-full text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(ASPECTS.some(([a, b]) => `${a}:${b}` === aspectValue)
                    ? ASPECTS
                    : [...ASPECTS, aspect]
                  ).map(([a, b]) => (
                    <SelectItem key={`${a}:${b}`} value={`${a}:${b}`} className="text-xs">
                      {a}:{b}
                      {b > a ? ` (${t('screens.portrait')})` : ''}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1">
              <Label className="text-[11px] font-normal text-muted-foreground">
                {t('screens.display')}
              </Label>
              <Select
                value={String(spec.display ?? 0)}
                onValueChange={(v) => set({ display: Number(v) })}
              >
                <SelectTrigger size="sm" className="h-8 w-full text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[0, 1, 2, 3, 4, 5, 6, 7].map((d) => (
                    <SelectItem key={d} value={String(d)} className="text-xs">
                      {t('screens.displayN', { n: d + 1 })}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          {solved && (
            <span className="text-[11px] text-muted-foreground">
              {t('screens.size', {
                w: solved.width_cm.toFixed(1),
                h: solved.height_cm.toFixed(1)
              })}
              {solved.residual_cm !== null &&
                solved.residual_cm !== undefined &&
                ` · ${t('screens.residual', { cm: solved.residual_cm.toFixed(1) })}`}
            </span>
          )}

          {/* placement: measured corners or attached to an edge of another screen */}
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <Label className="text-[11px] font-normal text-muted-foreground">
                {t('screens.placement')}
              </Label>
              <Segmented
                value={spec.attach ? 'attach' : 'corners'}
                onChange={(m) =>
                  m === 'corners'
                    ? set({ attach: null })
                    : targets.length === 0
                      ? toast.info(
                          t(others.length ? 'screens.attachNoTarget' : 'screens.attachNoOther')
                        )
                      : set({
                          corners: {},
                          attach: {
                            screen: targets[0].id,
                            edge: 'left',
                            to_edge: 'right',
                            angle_deg: 180
                          }
                        })
                }
                options={[
                  { value: 'corners', label: t('screens.placeCorners') },
                  { value: 'attach', label: t('screens.placeAttach') }
                ]}
              />
            </div>
          </div>

          {attach ? (
            <div className="flex flex-col gap-2 rounded-md border border-dashed p-2">
              <div className="flex flex-col gap-1">
                <Label className="text-[11px] font-normal text-muted-foreground">
                  {t('screens.attachTo')}
                </Label>
                <Select
                  value={attach.screen}
                  onValueChange={(v) => set({ attach: { ...attach, screen: v } })}
                >
                  <SelectTrigger size="sm" className="h-8 w-full text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {targets.map((s) => (
                      <SelectItem key={s.id} value={s.id} className="text-xs">
                        {screens.indexOf(s) + 1} · {s.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="grid grid-cols-[1fr_1fr_6rem] gap-2">
                <EdgeSelect
                  label={t('screens.attachEdge')}
                  value={attach.edge ?? 'left'}
                  onChange={(e) => set({ attach: { ...attach, edge: e } })}
                />
                <EdgeSelect
                  label={t('screens.attachToEdge', { name: target?.name ?? '' })}
                  value={attach.to_edge ?? 'right'}
                  onChange={(e) => set({ attach: { ...attach, to_edge: e } })}
                />
                <Num
                  label={t('screens.attachAngle')}
                  value={attach.angle_deg ?? 180}
                  schema={{ type: 'number', minimum: 10, maximum: 350 }}
                  onChange={(v) => set({ attach: { ...attach, angle_deg: v } })}
                />
              </div>
              <span className="text-[11px] text-muted-foreground">{t('screens.attachHint')}</span>
            </div>
          ) : (
            <div className="flex flex-col gap-1">
              <Label className="text-[11px] font-normal text-muted-foreground">
                {t('screens.corners')}
              </Label>
              <div className="grid grid-cols-2 gap-2 rounded-md border border-dashed p-2">
                {CORNERS.map((c) => (
                  <div key={c} className="flex flex-col gap-1">
                    <span className="text-[10px] text-muted-foreground">
                      {t(`screens.corner.${c}`)}
                    </span>
                    <Select value={corners[c] ?? NONE} onValueChange={(v) => setCorner(c, v)}>
                      <SelectTrigger size="sm" className="h-8 w-full text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={NONE} className="text-xs">
                          –
                        </SelectItem>
                        {points.map((p, i) => (
                          <SelectItem key={p.id} value={p.id} className="text-xs">
                            {pointLabel(i)}
                            {p.name ? ` ${p.name}` : ''}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                ))}
              </div>
              <span className="text-[11px] text-muted-foreground">
                {nCorners >= 3
                  ? t('screens.cornersFit')
                  : nCorners === 2
                    ? t('screens.cornersUpright')
                    : t('screens.cornersNeeded')}
              </span>
              {solved?.method === 'upright' && (
                <span className="text-[11px] text-muted-foreground">
                  {solved.level_from
                    ? t('screens.uprightLike', { screens: solved.level_from })
                    : t('screens.uprightAxes')}
                </span>
              )}
            </div>
          )}

          {/* fine adjustment */}
          <div className="flex flex-col gap-2 rounded-md bg-muted/40 p-2">
            <span className="text-[11px] font-medium">{t('screens.adjust')}</span>
            <Vec3Fields
              value={(spec.offset_cm ?? [0, 0, 0]) as Vec3}
              labels={[t('screens.offsetRight'), t('screens.offsetUp'), t('screens.offsetToward')]}
              onChange={(v) => set({ offset_cm: v })}
            />
            <Vec3Fields
              value={(spec.rotation_deg ?? [0, 0, 0]) as Vec3}
              labels={[t('screens.yaw'), t('screens.pitch'), t('screens.roll')]}
              onChange={(v) => set({ rotation_deg: v })}
            />
            <span className="text-[11px] text-muted-foreground">{t('screens.adjustHint')}</span>
          </div>
        </>
      )}
    </div>
  )
}

function EdgeSelect({
  label,
  value,
  onChange
}: {
  label: string
  value: Edge
  onChange: (edge: Edge) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <Label className="truncate text-[11px] font-normal text-muted-foreground" title={label}>
        {label}
      </Label>
      <Select value={value} onValueChange={(v) => onChange(v as Edge)}>
        <SelectTrigger size="sm" className="h-8 w-full text-xs">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {EDGES.map((e) => (
            <SelectItem key={e} value={e} className="text-xs">
              {t(`screens.edge.${e}`)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}
