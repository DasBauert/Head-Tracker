import { RotateCw, Zap } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Tooltip, TooltipContent, TooltipTrigger } from '@renderer/components/ui/tooltip'
import type { ApplyMode } from '@renderer/lib/schema'
import { cn } from '@renderer/lib/utils'

/** Shows whether a setting takes effect immediately or only after restarting the running session. */
export function ApplyBadge({ mode }: { mode: ApplyMode }): React.JSX.Element | null {
  const { t } = useTranslation()
  if (mode === 'mixed') return null
  const live = mode === 'live'
  const Icon = live ? Zap : RotateCw
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          className={cn(
            'inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide',
            live ? 'bg-primary/10 text-primary' : 'bg-warning/10 text-warning'
          )}
        >
          <Icon className="size-3" />
          {t(`settings.apply.${mode}`)}
        </span>
      </TooltipTrigger>
      <TooltipContent>{t(`settings.apply.${mode}Hint`)}</TooltipContent>
    </Tooltip>
  )
}
