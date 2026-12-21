import { cn } from '@renderer/lib/utils'

/** Compact switch between a few options (e.g. marker A / B, raw image / mask). */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  className
}: {
  value: T
  options: { value: T; label: React.ReactNode }[]
  onChange: (value: T) => void
  className?: string
}): React.JSX.Element {
  return (
    <div role="tablist" className={cn('inline-flex gap-1 rounded-lg bg-muted p-1', className)}>
      {options.map((o) => (
        <button
          key={o.value}
          role="tab"
          aria-selected={o.value === value}
          onClick={() => onChange(o.value)}
          className={cn(
            'flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition-colors',
            o.value === value
              ? 'bg-background text-foreground shadow-sm'
              : 'text-muted-foreground hover:text-foreground'
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
