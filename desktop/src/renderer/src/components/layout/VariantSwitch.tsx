import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'

import { cn } from '@renderer/lib/utils'
import { NAV, VARIANTS, type Variant } from '@renderer/nav'

/** Dual/single switch - stays on the same page if it exists in the other variant. */
export function VariantSwitch({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { pathname } = useLocation()

  const switchTo = (target: Variant): void => {
    const page = pathname.split('/')[2] ?? 'overview'
    const exists = page === 'settings' || NAV[target].some((item) => item.id === page)
    navigate(`/${target}/${exists ? page : 'overview'}`)
  }

  return (
    <div
      role="tablist"
      className="grid grid-cols-2 gap-1 rounded-lg bg-sidebar-accent/60 p-1 group-data-[collapsible=icon]:hidden"
    >
      {VARIANTS.map((v) => (
        <button
          key={v}
          role="tab"
          aria-selected={v === variant}
          title={t(`variants.${v}_hint`)}
          onClick={() => switchTo(v)}
          className={cn(
            'rounded-md px-2 py-1.5 text-xs font-medium transition-colors',
            v === variant
              ? 'bg-primary text-primary-foreground shadow-sm'
              : 'text-sidebar-foreground/70 hover:bg-sidebar-accent hover:text-sidebar-foreground'
          )}
        >
          {t(`variants.${v}`)}
        </button>
      ))}
    </div>
  )
}
