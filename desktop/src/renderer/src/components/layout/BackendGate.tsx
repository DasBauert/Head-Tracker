import { useState } from 'react'
import { Loader2, RotateCcw, ServerCrash } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Button } from '@renderer/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from '@renderer/components/ui/card'
import { restartBackend, useBackend } from '@renderer/lib/backend'

/**
 * Shows the page only once the backend is ready - otherwise the start or error
 * state. The sidebar stays usable (it lies outside this gate).
 */
export function BackendGate({ children }: { children: React.ReactNode }): React.JSX.Element {
  const { t } = useTranslation()
  const status = useBackend()
  const [restarting, setRestarting] = useState(false)

  if (status.phase === 'ready') return <>{children}</>

  if (status.phase === 'starting') {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-muted-foreground">
        <Loader2 className="size-6 animate-spin text-primary" />
        <p className="text-sm">{t('backend.startingLong')}</p>
      </div>
    )
  }

  const restart = async (): Promise<void> => {
    setRestarting(true)
    try {
      await restartBackend()
    } finally {
      setRestarting(false)
    }
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-6">
      <Card className="border-destructive/40">
        <CardHeader>
          <div className="flex items-start gap-3">
            <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-destructive/15 text-destructive">
              <ServerCrash className="size-4.5" />
            </div>
            <div className="min-w-0 flex-1">
              <CardTitle className="text-base">{t('backend.failedTitle')}</CardTitle>
              <CardDescription className="selectable mt-1 break-words">
                {status.error ?? t('backend.stopped')}
              </CardDescription>
            </div>
            <Button onClick={restart} disabled={restarting}>
              {restarting ? <Loader2 className="animate-spin" /> : <RotateCcw />}
              {t('backend.restart')}
            </Button>
          </div>
        </CardHeader>
        {status.log.length > 0 && (
          <CardContent>
            <p className="mb-2 text-xs font-medium text-muted-foreground">{t('backend.lastLog')}</p>
            <pre className="selectable max-h-80 overflow-auto rounded-md bg-background p-3 font-mono text-xs leading-relaxed text-muted-foreground">
              {status.log.slice(-40).join('\n')}
            </pre>
          </CardContent>
        )}
      </Card>
    </div>
  )
}
