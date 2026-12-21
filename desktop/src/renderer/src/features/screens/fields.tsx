import { NumberInput } from '@renderer/components/settings/NumberInput'
import { Label } from '@renderer/components/ui/label'
import type { JsonSchema } from '@renderer/lib/schema'
import { cn } from '@renderer/lib/utils'
import type { Vec3 } from './layout'

const NUMBER: JsonSchema = { type: 'number' }

/** Number field with a small label above it. */
export function Num({
  label,
  value,
  onChange,
  schema = NUMBER,
  className,
  title
}: {
  label: React.ReactNode
  value: number
  onChange: (v: number) => void
  schema?: JsonSchema
  className?: string
  title?: string
}): React.JSX.Element {
  return (
    <div className={cn('flex min-w-0 flex-col gap-1', className)} title={title}>
      <Label className="text-[11px] font-normal text-muted-foreground">{label}</Label>
      <NumberInput
        value={value}
        schema={schema}
        onChange={(v) => v !== null && onChange(v)}
        className="h-8 text-xs"
      />
    </div>
  )
}

/** Three number fields (x/y/z or similar) in one row. */
export function Vec3Fields({
  value,
  onChange,
  labels = ['X', 'Y', 'Z'],
  schema
}: {
  value: Vec3
  onChange: (v: Vec3) => void
  labels?: [React.ReactNode, React.ReactNode, React.ReactNode]
  schema?: JsonSchema
}): React.JSX.Element {
  return (
    <div className="grid grid-cols-3 gap-2">
      {([0, 1, 2] as const).map((i) => (
        <Num
          key={i}
          label={labels[i]}
          value={value[i]}
          schema={schema}
          onChange={(v) => {
            const next = [...value] as Vec3
            next[i] = v
            onChange(next)
          }}
        />
      ))}
    </div>
  )
}
