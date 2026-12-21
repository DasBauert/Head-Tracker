import { Check } from 'lucide-react'

import { cn } from '@renderer/lib/utils'

export interface StepDef<T extends string> {
  id: T
  label: string
  done?: boolean
}

/** Horizontal sequence of steps: numbered, done steps with a check mark, freely clickable. */
export function Stepper<T extends string>({
  steps,
  current,
  onSelect
}: {
  steps: StepDef<T>[]
  current: T
  onSelect: (id: T) => void
}): React.JSX.Element {
  return (
    <ol className="flex items-center gap-1 overflow-x-auto rounded-lg border bg-card p-1.5">
      {steps.map((s, i) => {
        const active = s.id === current
        return (
          <li key={s.id} className="flex min-w-0 flex-1 items-center gap-1">
            <button
              onClick={() => onSelect(s.id)}
              className={cn(
                'flex min-w-0 flex-1 items-center gap-2 rounded-md px-3 py-2 text-left text-sm transition-colors',
                active
                  ? 'bg-primary/15 text-foreground ring-1 ring-primary/40'
                  : 'text-muted-foreground hover:bg-accent'
              )}
            >
              <span
                className={cn(
                  'flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold',
                  s.done
                    ? 'bg-success/20 text-success'
                    : active
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-muted text-muted-foreground'
                )}
              >
                {s.done ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className="truncate">{s.label}</span>
            </button>
            {i < steps.length - 1 && <span className="h-px w-3 shrink-0 bg-border" />}
          </li>
        )
      })}
    </ol>
  )
}
