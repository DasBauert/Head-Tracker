import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { AxisPoint, Vec3, ViewDef } from './axisViews'

const AXIS_NAMES = ['X', 'Y', 'Z']
const HALF = 25 // visible area +-25 cm
const SNAP = 0.5

const snap = (v: number): number => Math.round(v / SNAP) * SNAP

/**
 * One orthographic view: grid (5 cm), origin, dashed outline through the points
 * and the points themselves (draggable unless fixed or without onMove).
 */
export function AxisView({
  view,
  points,
  selected,
  onSelect,
  onMove
}: {
  view: ViewDef
  points: AxisPoint[]
  selected: number | null
  onSelect: (index: number | null) => void
  onMove?: (index: number, point: Vec3) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const svg = useRef<SVGSVGElement>(null)
  const [dragging, setDragging] = useState<number | null>(null)
  const toSvg = (p: Vec3): [number, number] => [p[view.h] * view.hSign, p[view.v] * view.vSign]

  const fromEvent = (e: React.PointerEvent): [number, number] | null => {
    const ctm = svg.current?.getScreenCTM()
    if (!ctm) return null
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse())
    return [snap(p.x * view.hSign), snap(p.y * view.vSign)]
  }

  const move = (e: React.PointerEvent): void => {
    if (dragging === null || !onMove) return
    const hv = fromEvent(e)
    if (!hv) return
    const next = [...points[dragging].at] as Vec3
    next[view.h] = Math.max(-HALF, Math.min(HALF, hv[0]))
    next[view.v] = Math.max(-HALF, Math.min(HALF, hv[1]))
    onMove(dragging, next)
  }

  const grid: React.JSX.Element[] = []
  for (let g = -HALF; g <= HALF; g += 5)
    grid.push(
      <g key={g} className={g === 0 ? 'stroke-muted-foreground/40' : 'stroke-border'}>
        <line x1={g} y1={-HALF} x2={g} y2={HALF} strokeWidth={0.12} />
        <line x1={-HALF} y1={g} x2={HALF} y2={g} strokeWidth={0.12} />
      </g>
    )

  // crosshairs first, the dots lie on top
  const order = points.map((_, i) => i).sort((a, b) => +!points[a].cross - +!points[b].cross)
  const outline = points.filter((p) => !p.cross)

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between text-xs">
        <span className="font-medium">{t(`rig.views.${view.id}`)}</span>
        <span className="font-mono text-muted-foreground">
          {AXIS_NAMES[view.h]} {view.hSign < 0 ? '←' : '→'} · {AXIS_NAMES[view.v]}{' '}
          {view.vSign < 0 ? '↑' : '↓'}
        </span>
      </div>
      <svg
        ref={svg}
        viewBox={`${-HALF - 1} ${-HALF - 1} ${2 * HALF + 2} ${2 * HALF + 2}`}
        className="aspect-square w-full touch-none rounded-md border bg-card select-none"
        onPointerMove={move}
        onPointerUp={() => setDragging(null)}
        onPointerLeave={() => setDragging(null)}
        onPointerDown={(e) => {
          if (e.target === svg.current) onSelect(null)
        }}
      >
        {grid}
        {view.camera === 'right' && (
          <text x={HALF - 0.5} y={HALF - 1} textAnchor="end" className="fill-primary text-[2.2px]">
            {t('rig.cameraThisWay')} →
          </text>
        )}
        {view.camera === 'bottom' && (
          <text x={0} y={HALF - 0.8} textAnchor="middle" className="fill-primary text-[2.2px]">
            ↓ {t('rig.cameraThisWay')}
          </text>
        )}
        {/* origin */}
        <g className="stroke-foreground" strokeWidth={0.25}>
          <line x1={-1.5} y1={0} x2={1.5} y2={0} />
          <line x1={0} y1={-1.5} x2={0} y2={1.5} />
        </g>
        <polygon
          points={outline.map((p) => toSvg(p.at).join(',')).join(' ')}
          className="fill-primary/5 stroke-muted-foreground"
          strokeWidth={0.2}
          strokeDasharray="0.8 0.6"
        />
        {order.map((i) => {
          const point = points[i]
          const [x, y] = toSvg(point.at)
          const active = selected === i
          const draggable = Boolean(onMove) && !point.fixed
          return (
            <g
              key={i}
              className={draggable ? 'cursor-grab' : undefined}
              onPointerDown={(e) => {
                e.stopPropagation()
                onSelect(i)
                if (!draggable) return
                ;(e.currentTarget.ownerSVGElement as SVGSVGElement).setPointerCapture(e.pointerId)
                setDragging(i)
              }}
            >
              {point.cross ? (
                <g stroke={point.color} strokeWidth={active ? 0.5 : 0.35}>
                  <circle cx={x} cy={y} r={1.4} fill="none" />
                  <line x1={x - 2.2} y1={y} x2={x + 2.2} y2={y} />
                  <line x1={x} y1={y - 2.2} x2={x} y2={y + 2.2} />
                </g>
              ) : (
                <>
                  <circle cx={x} cy={y} r={active ? 1.9 : 1.5} fill={point.color} />
                  <text
                    x={x}
                    y={y + 0.75}
                    textAnchor="middle"
                    className="pointer-events-none fill-black text-[2px] font-bold"
                  >
                    {point.label}
                  </text>
                </>
              )}
            </g>
          )
        })}
      </svg>
    </div>
  )
}
