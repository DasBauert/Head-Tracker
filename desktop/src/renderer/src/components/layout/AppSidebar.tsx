import { Check, ScanEye, Settings } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { NavLink, useLocation } from 'react-router-dom'

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail
} from '@renderer/components/ui/sidebar'
import { usePageText } from '@renderer/i18n/usePageText'
import { useBackend } from '@renderer/lib/backend'
import { useSetups, useSetupStatus } from '@renderer/lib/queries'
import { NAV, type NavItem, type NavSection, type Variant } from '@renderer/nav'
import { SetupSwitcher } from '@renderer/components/setups/SetupSwitcher'
import { VariantSwitch } from './VariantSwitch'

function NavEntry({
  variant,
  item,
  index,
  step
}: {
  variant: Variant
  item: NavItem
  index?: number
  /** setup progress of this step (setup entries only) */
  step?: { done: boolean; next: boolean }
}): React.JSX.Element {
  const { pathname } = useLocation()
  const to = `/${variant}/${item.id}`
  const { t } = useTranslation()
  const title = usePageText(variant, item.id).title
  const Icon = item.icon

  return (
    <SidebarMenuItem>
      <SidebarMenuButton asChild isActive={pathname === to} tooltip={title}>
        <NavLink to={to}>
          <Icon />
          <span className="flex-1 truncate">{title}</span>
          {step?.done ? (
            <Check className="size-3.5 text-success group-data-[collapsible=icon]:hidden" />
          ) : step?.next ? (
            <span
              className="size-2 rounded-full bg-primary group-data-[collapsible=icon]:hidden"
              title={t('overview.nextStep')}
            />
          ) : (
            index !== undefined && (
              <span className="font-mono text-[10px] text-sidebar-foreground/40 group-data-[collapsible=icon]:hidden">
                {index}
              </span>
            )
          )}
        </NavLink>
      </SidebarMenuButton>
    </SidebarMenuItem>
  )
}

type StepState = (id: string) => { done: boolean; next: boolean } | undefined

/** Sidebar with data from the backend - API hooks need the backend URL. */
function ConnectedSidebar({ variant }: { variant: Variant }): React.JSX.Element {
  const status = useSetupStatus(variant).data
  const hasSetup = Boolean(useSetups(variant).data?.active)
  const stepState: StepState = (id) => {
    const st = hasSetup ? status?.steps.find((x) => x.id === id) : undefined
    return st ? { done: st.done, next: status?.next_step === id } : undefined
  }
  return (
    <SidebarView
      variant={variant}
      stepState={stepState}
      setupSwitcher={<SetupSwitcher variant={variant} />}
    />
  )
}

function SidebarView({
  variant,
  stepState,
  setupSwitcher
}: {
  variant: Variant
  stepState?: StepState
  setupSwitcher?: React.ReactNode
}): React.JSX.Element {
  const { t } = useTranslation()
  const items = NAV[variant]
  const section = (s: NavSection): NavItem[] => items.filter((i) => i.section === s)

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="gap-3 p-3">
        <div className="flex items-center gap-2 px-1">
          <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary/15 text-primary ring-1 ring-primary/30">
            <ScanEye className="size-4.5" />
          </div>
          <div className="min-w-0 group-data-[collapsible=icon]:hidden">
            <div className="truncate text-sm font-semibold">{t('app.name')}</div>
            <div className="truncate text-xs text-sidebar-foreground/50">{t('app.tagline')}</div>
          </div>
        </div>
        <VariantSwitch variant={variant} />
        {setupSwitcher}
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarMenu>
            {section('overview').map((item) => (
              <NavEntry key={item.id} variant={variant} item={item} />
            ))}
          </SidebarMenu>
        </SidebarGroup>

        {(['setup', 'live', 'tools'] as const).map((s) => (
          <SidebarGroup key={s}>
            <SidebarGroupLabel>{t(`sections.${s}`)}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {section(s).map((item, i) => (
                  // setup steps numbered: recommended order when setting up
                  <NavEntry
                    key={item.id}
                    variant={variant}
                    item={item}
                    index={s === 'setup' ? i + 1 : undefined}
                    step={s === 'setup' ? stepState?.(item.id) : undefined}
                  />
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>

      <SidebarFooter>
        <SidebarMenu>
          <NavEntry variant={variant} item={{ id: 'settings', icon: Settings, section: 'tools' }} />
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}

// The sidebar lies outside the BackendGate and stays usable while the backend
// is starting or has failed - only then without setup data.
export function AppSidebar({ variant }: { variant: Variant }): React.JSX.Element {
  const { phase } = useBackend()
  return phase === 'ready' ? (
    <ConnectedSidebar variant={variant} />
  ) : (
    <SidebarView variant={variant} />
  )
}
