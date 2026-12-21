import {
  Activity,
  Camera,
  Crosshair,
  Database,
  FileChartColumn,
  Gauge,
  LayoutDashboard,
  MonitorSmartphone,
  Palette,
  Radio,
  ScanFace,
  SquareDashed,
  Target,
  Triangle,
  type LucideIcon
} from 'lucide-react'

export type Variant = 'dual' | 'single'
export const VARIANTS: Variant[] = ['dual', 'single']

export type NavSection = 'overview' | 'setup' | 'live' | 'tools'

export interface NavItem {
  /** route segment below /:variant/ - also the i18n key pages.<id> */
  id: string
  icon: LucideIcon
  section: NavSection
}

/**
 * Navigation per variant. The order of the setup entries is the recommended
 * order when setting up - the sidebar numbers them.
 */
export const NAV: Record<Variant, NavItem[]> = {
  dual: [
    { id: 'overview', icon: LayoutDashboard, section: 'overview' },
    { id: 'cameras', icon: Camera, section: 'setup' },
    { id: 'calibration', icon: Target, section: 'setup' },
    { id: 'marker-colors', icon: Palette, section: 'setup' },
    { id: 'exclusion-zones', icon: SquareDashed, section: 'setup' },
    { id: 'head-geometry', icon: ScanFace, section: 'setup' },
    { id: 'tracking', icon: Activity, section: 'live' },
    { id: 'screens', icon: MonitorSmartphone, section: 'live' },
    { id: 'measure', icon: Crosshair, section: 'tools' },
    { id: 'benchmark', icon: Gauge, section: 'tools' },
    { id: 'dataset', icon: Database, section: 'tools' },
    { id: 'log-analysis', icon: FileChartColumn, section: 'tools' },
    { id: 'udp-monitor', icon: Radio, section: 'tools' }
  ],
  single: [
    { id: 'overview', icon: LayoutDashboard, section: 'overview' },
    { id: 'cameras', icon: Camera, section: 'setup' },
    { id: 'rig', icon: Triangle, section: 'setup' },
    { id: 'calibration', icon: Target, section: 'setup' },
    { id: 'tracking', icon: Activity, section: 'live' },
    { id: 'screens', icon: MonitorSmartphone, section: 'live' },
    { id: 'benchmark', icon: Gauge, section: 'tools' },
    { id: 'log-analysis', icon: FileChartColumn, section: 'tools' },
    { id: 'udp-monitor', icon: Radio, section: 'tools' }
  ]
}

export function isVariant(value: string | undefined): value is Variant {
  return value === 'dual' || value === 'single'
}
