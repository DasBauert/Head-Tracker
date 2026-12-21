import { Loader2, Square } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Button } from '@renderer/components/ui/button'
import { useSession, useStopSession } from '@renderer/lib/queries'
import { cn } from '@renderer/lib/utils'

/** "Cameras in use by: Tracking · Stop" - always shows who has the cameras right now. */
export function SessionBanner(): React.JSX.Element | null {
  const { t } = useTranslation()
  const session = useSession().data
  const stop = useStopSession()
  if (!session || session.state === 'stopped') return null

  const error = session.state === 'error'
  return (
    <div
      className={cn(
        'flex items-center gap-2 rounded-full border py-0.5 pr-0.5 pl-2.5 text-xs',
        error ? 'border-destructive/40 bg-destructive/10' : 'border-primary/30 bg-primary/10'
      )}
      title={session.error ?? undefined}
    >
      {session.state === 'starting' ? (
        <Loader2 className="size-3 animate-spin text-primary" />
      ) : (
        <span
          className={cn(
            'size-2 rounded-full',
            error ? 'bg-destructive' : 'animate-pulse bg-primary'
          )}
        />
      )}
      <span className="text-muted-foreground">
        {error ? t('session.failed') : t('session.inUse')}
      </span>
      <span className="font-medium">{session.label}</span>
      <Button
        size="sm"
        variant="ghost"
        className="h-6 rounded-full px-2 text-xs"
        disabled={stop.isPending}
        onClick={() => stop.mutate()}
      >
        <Square className="size-3" />
        {error ? t('session.dismiss') : t('session.stop')}
      </Button>
    </div>
  )
}
