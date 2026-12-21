import { AlertTriangle, ArrowRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { Button } from '@renderer/components/ui/button'
import { useSetupStatus } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

/**
 * What tracking still needs (from the setup progress), each with a link to the
 * matching page. Returns blocked=true so the page locks the start.
 */
export function useTrackingBlockers(variant: Variant): {
  blocked: boolean
  notice: React.JSX.Element | null
} {
  const { t } = useTranslation()
  const status = useSetupStatus(variant).data
  const blockers = status?.blockers ?? []
  if (!blockers.length) return { blocked: false, notice: null }
  return {
    blocked: true,
    notice: (
      <div className="flex flex-col gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
        <span className="flex items-center gap-2">
          <AlertTriangle className="size-4 shrink-0" />
          {t('tracking.blocked')}
        </span>
        <div className="flex flex-wrap gap-2 pl-6">
          {blockers.map((b) => (
            <Button key={b} asChild size="sm" variant="outline" className="h-7">
              <Link to={`/${variant}/${b}`}>
                {t(`tracking.blocker.${b}`)}
                <ArrowRight />
              </Link>
            </Button>
          ))}
        </div>
      </div>
    )
  }
}
