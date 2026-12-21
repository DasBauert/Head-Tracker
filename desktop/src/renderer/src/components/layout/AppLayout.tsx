import { useTranslation } from 'react-i18next'
import { Navigate, Outlet, useLocation, useParams } from 'react-router-dom'

import { Separator } from '@renderer/components/ui/separator'
import { SidebarInset, SidebarProvider, SidebarTrigger } from '@renderer/components/ui/sidebar'
import { usePageText } from '@renderer/i18n/usePageText'
import { ApiProvider } from '@renderer/lib/api'
import { useBackend } from '@renderer/lib/backend'
import { isVariant } from '@renderer/nav'
import { AppSidebar } from './AppSidebar'
import { BackendGate } from './BackendGate'
import { PageErrorBoundary } from './PageErrorBoundary'
import { ConnectionBadge } from './ConnectionBadge'
import { SessionBanner } from './SessionBanner'

export function AppLayout(): React.JSX.Element {
  const { t } = useTranslation()
  const { variant } = useParams()
  const { pathname } = useLocation()
  const { phase } = useBackend()
  const page = pathname.split('/')[2] ?? 'overview'
  const text = usePageText(isVariant(variant) ? variant : 'dual', page)
  if (!isVariant(variant)) return <Navigate to="/dual/overview" replace />

  return (
    // ApiProvider also covers the header (SessionBanner queries the backend);
    // API hooks only run when the backend is ready though (gate or phase check)
    <ApiProvider>
      <SidebarProvider>
        <AppSidebar variant={variant} />
        <SidebarInset className="min-w-0">
          <header className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
            <SidebarTrigger aria-label={t('common.toggleSidebar')} />
            <Separator orientation="vertical" className="mr-1 data-[orientation=vertical]:h-4" />
            <span className="text-sm text-muted-foreground">{t(`variants.${variant}`)}</span>
            <span className="text-sm text-muted-foreground/50">/</span>
            <span className="text-sm font-medium">{text.title}</span>
            <div className="ml-auto flex items-center gap-2">
              {phase === 'ready' && <SessionBanner />}
              <ConnectionBadge />
            </div>
          </header>
          <main className="min-h-0 flex-1 overflow-auto">
            <BackendGate>
              <PageErrorBoundary resetKey={pathname}>
                <Outlet />
              </PageErrorBoundary>
            </BackendGate>
          </main>
        </SidebarInset>
      </SidebarProvider>
    </ApiProvider>
  )
}
