import { useRef } from 'react'
import { useTranslation } from 'react-i18next'

import { NumberInput } from '@renderer/components/settings/NumberInput'
import { Label } from '@renderer/components/ui/label'

const HUES = 180 // OpenCV hue 0-179 = 0-358 degrees
const OUTER = 50
const INNER = 34
const MIDDLE = (OUTER + INNER) / 2
const GRAB_HUES = 8 // a handle is grabbed this close, otherwise the arc turns

const wrap = (hue: number): number => ((hue % HUES) + HUES) % HUES
const point = (hue: number, radius: number): string => {
  const a = (hue / HUES) * 2 * Math.PI
  return `${(radius * Math.sin(a)).toFixed(2)} ${(-radius * Math.cos(a)).toFixed(2)}`
}
/** Shortest way from one hue to another, negative = counter-clockwise. */
const shortest = (from: number, to: number): number => wrap(to - from + HUES / 2) - HUES / 2

type Drag =
  { kind: 'lower' | 'upper' } | { kind: 'arc'; from: number; lower: number; upper: number }

/**
 * Colour wheel to choose a hue range: 0 degrees at the top, clockwise from lower
 * to upper, so the range may cross 0 (lower > upper).
 */
export function HueWheel({
  lower,
  upper,
  onChange
}: {
  lower: number
  upper: number
  onChange: (lower: number, upper: number) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const svg = useRef<SVGSVGElement>(null)
  const drag = useRef<Drag | null>(null)
  const width = wrap(upper - lower)

  /** Hue under the pointer and its distance from the centre (viewBox units). */
  const locate = (e: React.PointerEvent): { hue: number; radius: number } | null => {
    const ctm = svg.current?.getScreenCTM()
    if (!ctm) return null
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse())
    const degrees = (Math.atan2(p.x, -p.y) * 180) / Math.PI
    return { hue: wrap(Math.round(degrees / 2)), radius: Math.hypot(p.x, p.y) }
  }

  const start = (e: React.PointerEvent<SVGSVGElement>): void => {
    const at = locate(e)
    if (!at || at.radius < INNER - 6) return
    const toLower = Math.abs(shortest(at.hue, lower))
    const toUpper = Math.abs(shortest(at.hue, upper))
    const inside = wrap(at.hue - lower) <= width
    if (inside && Math.min(toLower, toUpper) > GRAB_HUES) {
      drag.current = { kind: 'arc', from: at.hue, lower, upper }
    } else {
      drag.current = { kind: toLower < toUpper ? 'lower' : 'upper' }
      apply(at.hue)
    }
    e.currentTarget.setPointerCapture(e.pointerId)
  }

  const apply = (hue: number): void => {
    const d = drag.current
    if (d?.kind === 'lower') onChange(hue, upper)
    else if (d?.kind === 'upper') onChange(lower, hue)
    else if (d?.kind === 'arc') {
      const by = shortest(d.from, hue)
      onChange(wrap(d.lower + by), wrap(d.upper + by))
    }
  }

  const handle = (which: 'lower' | 'upper', hue: number): React.JSX.Element => (
    <circle
      role="slider"
      tabIndex={0}
      aria-label={t(which === 'lower' ? 'markerColors.hueFrom' : 'markerColors.hueTo')}
      aria-valuemin={0}
      aria-valuemax={358}
      aria-valuenow={hue * 2}
      data-handle={which}
      cx={MIDDLE * Math.sin((hue / HUES) * 2 * Math.PI)}
      cy={-MIDDLE * Math.cos((hue / HUES) * 2 * Math.PI)}
      r={6}
      fill={`hsl(${hue * 2} 90% 50%)`}
      className="cursor-grab stroke-foreground outline-none focus-visible:stroke-primary"
      strokeWidth={1.5}
      onKeyDown={(e) => {
        const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]
        if (!step) return
        e.preventDefault()
        if (which === 'lower') onChange(wrap(hue + step), upper)
        else onChange(lower, wrap(hue + step))
      }}
    />
  )

  return (
    <div className="flex flex-col gap-2">
      <Label className="text-xs text-muted-foreground">{t('markerColors.hue')}</Label>
      <svg
        ref={svg}
        role="group"
        aria-label={t('markerColors.hueWheel')}
        viewBox="-58 -58 116 116"
        className="mx-auto w-44 touch-none select-none"
        onPointerDown={start}
        onPointerMove={(e) => {
          const at = drag.current && locate(e)
          if (at) apply(at.hue)
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        {Array.from({ length: HUES }, (_, hue) => (
          // a little wider than one hue, otherwise thin gaps show between the pieces
          <path
            key={hue}
            d={`M ${point(hue - 0.7, OUTER)} A ${OUTER} ${OUTER} 0 0 1 ${point(hue + 0.7, OUTER)} L ${point(hue + 0.7, INNER)} A ${INNER} ${INNER} 0 0 0 ${point(hue - 0.7, INNER)} Z`}
            fill={`hsl(${hue * 2} 90% 50%)`}
            opacity={wrap(hue - lower) <= width ? 1 : 0.15}
          />
        ))}
        {handle('lower', lower)}
        {handle('upper', upper)}
        <text textAnchor="middle" y={4} className="fill-foreground font-mono text-[11px]">
          {`${lower * 2}–${upper * 2}°`}
        </text>
      </svg>
      <div className="grid grid-cols-2 gap-3">
        {(['lower', 'upper'] as const).map((which) => {
          const hue = which === 'lower' ? lower : upper
          return (
            <label key={which} className="flex flex-col gap-1.5 text-xs text-muted-foreground">
              {t(which === 'lower' ? 'markerColors.hueFrom' : 'markerColors.hueTo')}
              <NumberInput
                className="h-8"
                schema={{ type: 'integer', minimum: 0, maximum: 359 }}
                value={hue * 2}
                onChange={(v) => {
                  if (v === null || v < 0 || v > 359) return
                  const next = wrap(Math.round(v / 2))
                  if (which === 'lower') onChange(next, upper)
                  else onChange(lower, next)
                }}
              />
            </label>
          )
        })}
      </div>
      <p className="text-xs text-muted-foreground">{t('markerColors.hueHint')}</p>
    </div>
  )
}
