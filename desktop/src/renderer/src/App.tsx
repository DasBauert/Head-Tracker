import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'

import { AppLayout } from '@renderer/components/layout/AppLayout'
import { Toaster } from '@renderer/components/ui/sonner'
import { TooltipProvider } from '@renderer/components/ui/tooltip'
import { PageRouter } from '@renderer/features/PageRouter'
import { BackendProvider } from '@renderer/lib/backend'

// HashRouter: when built, Electron loads the app via file:// - only hash URLs
// work there, without a server fallback.
function App(): React.JSX.Element {
  return (
    <BackendProvider>
      <TooltipProvider delayDuration={300}>
        <HashRouter>
          <Routes>
            <Route path="/:variant" element={<AppLayout />}>
              <Route index element={<Navigate to="overview" replace />} />
              <Route path=":page" element={<PageRouter />} />
            </Route>
            <Route path="*" element={<Navigate to="/dual/overview" replace />} />
          </Routes>
        </HashRouter>
        <Toaster position="bottom-right" />
      </TooltipProvider>
    </BackendProvider>
  )
}

export default App
