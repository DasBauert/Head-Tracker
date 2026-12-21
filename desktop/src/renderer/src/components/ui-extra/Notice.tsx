import { cn } from '@renderer/lib/utils'

const TONES = {
  info: 'border-primary/40 bg-primary/10 text-primary',
  warn: 'border-warning/40 bg-warning/10 text-warning',
  bad: 'border-destructive/40 bg-destructive/10 text-destructive',
  good: 'border-success/40 bg-success/10 text-success'
}

/** Single-line notice box (warning, error, info) with an icon. */
export function Notice({
  tone,
  icon: Icon,
  className,
  children
}: {
  tone: keyof typeof TONES
  icon: React.ComponentType<{ className?: string }>
  className?: string
  children: React.ReactNode
}): React.JSX.Element {
  return (
    <div
      className={cn(
        'flex items-center gap-2 rounded-md border px-3 py-2 text-sm',
        TONES[tone],
        className
      )}
    >
      <Icon className="size-4 shrink-0" />
      <span className="selectable flex-1">{children}</span>
    </div>
  )
}
