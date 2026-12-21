import { NumberInput } from '@renderer/components/settings/NumberInput'
import type { Vec3 } from './axisViews'

/** Coordinates of the points in cm, one row per point. */
export function PositionsTable({
  rows,
  selected,
  onSelect,
  onChange
}: {
  rows: { name: string; color: string; at: Vec3; fixed?: boolean }[]
  selected: number | null
  onSelect: (index: number) => void
  /** without it all rows are read-only */
  onChange?: (index: number, point: Vec3) => void
}): React.JSX.Element {
  return (
    <>
      <div className="grid grid-cols-[9rem_repeat(3,1fr)] gap-2 text-xs text-muted-foreground">
        <span />
        <span>X (cm)</span>
        <span>Y (cm)</span>
        <span>Z (cm)</span>
      </div>
      {rows.map((row, i) => (
        <div
          key={i}
          className={`grid grid-cols-[9rem_repeat(3,1fr)] items-center gap-2 rounded-md px-1 ${selected === i ? 'bg-accent' : ''}`}
          onFocus={() => onSelect(i)}
        >
          <span className="flex items-center gap-2 text-sm">
            <span className="size-3 rounded-full" style={{ background: row.color }} />
            {row.name}
          </span>
          {[0, 1, 2].map((axis) => (
            <NumberInput
              key={axis}
              value={row.at[axis]}
              schema={{ type: 'number' }}
              className="h-8 font-mono"
              disabled={row.fixed || !onChange}
              onChange={(v) => {
                if (v === null) return
                const next = [...row.at] as Vec3
                next[axis] = v
                onChange?.(i, next)
              }}
            />
          ))}
        </div>
      ))}
    </>
  )
}
