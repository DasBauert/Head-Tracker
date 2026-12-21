import { cn } from '@renderer/lib/utils'

/** Compact key figure: label, large value (monospace), optional unit/extra. */
export function StatTile({
  label,
  value,
  unit,
  hint,
  tone = 'default',
  className
}: {
  label: string
  value: React.ReactNode
  unit?: string
  hint?: React.ReactNode
  tone?: 'default' | 'good' | 'warn' | 'bad' | 'muted'
  className?: string
}): React.JSX.Element {
  return (
    <div
      className={cn('flex min-w-0 flex-col gap-1 rounded-lg border bg-card px-3 py-2.5', className)}
    >
      <span className="truncate text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      <span
        className={cn(
          'truncate font-mono text-xl tabular-nums',
          tone === 'good' && 'text-success',
          tone === 'warn' && 'text-warning',
          tone === 'bad' && 'text-destructive',
          tone === 'muted' && 'text-muted-foreground'
        )}
      >
        {value}
        {unit && <span className="ml-1 text-xs text-muted-foreground">{unit}</span>}
      </span>
      {hint && <span className="truncate text-xs text-muted-foreground">{hint}</span>}
    </div>
  )
}
