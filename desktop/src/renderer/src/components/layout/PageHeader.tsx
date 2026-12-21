import { useParams } from 'react-router-dom'

import { LoadFromSetupDialog } from '@renderer/components/setups/LoadFromSetupDialog'
import { useSetups } from '@renderer/lib/queries'
import { isVariant } from '@renderer/nav'
import { HelpButton } from './HelpButton'

/** Which sections a page can copy via "Load from another setup". */
const PAGE_SECTIONS: Record<string, string[]> = {
  'dual-cameras': ['cameras'],
  'dual-calibration': ['intrinsics_a', 'intrinsics_b', 'stereo', 'world'],
  'dual-marker-colors': ['marker-colors'],
  'dual-exclusion-zones': ['exclusion-zones'],
  'dual-head-geometry': ['head-geometry'],
  'single-cameras': ['cameras'],
  'single-rig': ['rig'],
  'single-calibration': ['intrinsics'],
  'dual-screens': ['screens'],
  'single-screens': ['screens']
}

export function PageHeader({
  title,
  description,
  actions,
  helpId
}: {
  title: string
  description?: string
  actions?: React.ReactNode
  /** Help of a part of the page (wizard step) instead of the whole page. */
  helpId?: string
}): React.JSX.Element {
  // help and "Load from another setup" for the current page - derived from the route
  const { variant, page } = useParams()
  const v = isVariant(variant) ? variant : 'dual'
  const all = useSetups(v).data?.sections
  const sections =
    isVariant(variant) && page
      ? page === 'settings'
        ? all
        : PAGE_SECTIONS[`${variant}-${page}`]
      : undefined
  return (
    <div className="flex items-start gap-4">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {variant && page && <HelpButton id={helpId ?? `${variant}-${page}`} />}
        </div>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {(actions || sections) && (
        <div className="flex shrink-0 items-center gap-2">
          {sections && isVariant(variant) && (
            <LoadFromSetupDialog variant={variant} sections={sections} />
          )}
          {actions}
        </div>
      )}
    </div>
  )
}
