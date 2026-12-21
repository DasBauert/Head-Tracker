import { Navigate, useParams } from 'react-router-dom'

import { Loader2 } from 'lucide-react'

import { useSetups } from '@renderer/lib/queries'
import { NAV, isVariant, type Variant } from '@renderer/nav'
import { BenchmarkPage } from './benchmark/BenchmarkPage'
import { CamerasPage } from './cameras/CamerasPage'
import { CalibrationPage } from './dual/calibration/CalibrationPage'
import { DatasetPage } from './dual/dataset/DatasetPage'
import { HeadGeometryPage } from './dual/head-geometry/HeadGeometryPage'
import { MarkerColorsPage } from './dual/marker-colors/MarkerColorsPage'
import { MeasurePage } from './dual/measure/MeasurePage'
import { TrackingPage } from './dual/tracking/TrackingPage'
import { ExclusionZonesPage } from './dual/zones/ExclusionZonesPage'
import { OverviewPage } from './overview/OverviewPage'
import { ScreensPage } from './screens/ScreensPage'
import { SettingsPage } from './settings/SettingsPage'
import { FirstSetupPage } from './setups/FirstSetupPage'
import { SingleCalibrationPage } from './single/calibration/SingleCalibrationPage'
import { RigPage } from './single/rig/RigPage'
import { SingleTrackingPage } from './single/tracking/SingleTrackingPage'
import { LogAnalysisPage } from './tools/LogAnalysisPage'
import { UdpMonitorPage } from './tools/UdpMonitorPage'

/** Pages per variant ("<variant>/<page>"). */
const PAGES: Partial<Record<string, () => React.JSX.Element>> = {
  'dual/overview': () => <OverviewPage variant="dual" />,
  'single/overview': () => <OverviewPage variant="single" />,
  'dual/cameras': () => <CamerasPage variant="dual" />,
  'single/cameras': () => <CamerasPage variant="single" />,
  'dual/marker-colors': () => <MarkerColorsPage />,
  'dual/exclusion-zones': () => <ExclusionZonesPage />,
  'dual/calibration': () => <CalibrationPage />,
  'dual/head-geometry': () => <HeadGeometryPage />,
  'dual/tracking': () => <TrackingPage />,
  'dual/measure': () => <MeasurePage />,
  'dual/screens': () => <ScreensPage variant="dual" />,
  'single/screens': () => <ScreensPage variant="single" />,
  'dual/benchmark': () => <BenchmarkPage variant="dual" />,
  'dual/dataset': () => <DatasetPage />,
  'dual/log-analysis': () => <LogAnalysisPage variant="dual" />,
  'dual/udp-monitor': () => <UdpMonitorPage variant="dual" />,
  'single/calibration': () => <SingleCalibrationPage />,
  'single/rig': () => <RigPage />,
  'single/tracking': () => <SingleTrackingPage />,
  'single/benchmark': () => <BenchmarkPage variant="single" />,
  'single/log-analysis': () => <LogAnalysisPage variant="single" />,
  'single/udp-monitor': () => <UdpMonitorPage variant="single" />
}

/**
 * Picks the page for /:variant/:page. Both variants share paths (e.g.
 * "cameras") but partly have their own pages - the mapping lives here centrally.
 */
export function PageRouter(): React.JSX.Element {
  const { variant, page } = useParams()
  if (!isVariant(variant)) return <Navigate to="/dual/overview" replace />
  return <VariantPage key={variant} variant={variant} page={page} />
}

/** Pages of a variant - without an active setup the setup selection first. */
function VariantPage({ variant, page }: { variant: Variant; page?: string }): React.JSX.Element {
  const setups = useSetups(variant)
  if (setups.isLoading) return <Loader2 className="m-6 size-5 animate-spin text-muted-foreground" />
  if (setups.data && !setups.data.active) return <FirstSetupPage variant={variant} />
  if (page === 'settings') return <SettingsPage key={variant} variant={variant} />

  const item = NAV[variant].find((i) => i.id === page)
  if (!item) return <Navigate to={`/${variant}/overview`} replace />
  const page_ = PAGES[`${variant}/${item.id}`]
  if (page_)
    return (
      <div key={`${variant}-${item.id}`} className="contents">
        {page_()}
      </div>
    )
  return <Navigate to={`/${variant}/overview`} replace />
}
