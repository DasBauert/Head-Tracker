import { useTranslation } from 'react-i18next'

import { useBackend } from '@renderer/lib/backend'
import { cn } from '@renderer/lib/utils'

const DOT = {
  ready: 'bg-success',
  starting: 'bg-warning animate-pulse',
  failed: 'bg-destructive',
  stopped: 'bg-muted-foreground'
} as const

/** Connection status to the Python backend, plus a hint for fake cameras. */
export function ConnectionBadge(): React.JSX.Element {
  const { t } = useTranslation()
  const { phase, fakeCameras, url } = useBackend()
  return (
    <div className="flex items-center gap-2">
      {phase === 'ready' && fakeCameras && (
        <span className="rounded-full border border-warning/40 bg-warning/10 px-2.5 py-1 text-xs text-warning">
          {t('backend.fakeCameras')}
        </span>
      )}
      <div
        title={url ?? undefined}
        className="flex items-center gap-2 rounded-full border bg-card px-2.5 py-1 text-xs text-muted-foreground"
      >
        <span className={cn('size-2 rounded-full', DOT[phase])} />
        {t(`backend.${phase}`)}
      </div>
    </div>
  )
}
