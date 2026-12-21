import { Camera, Loader2, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useQueryClient } from '@tanstack/react-query'

import { Badge } from '@renderer/components/ui/badge'
import { Button } from '@renderer/components/ui/button'
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from '@renderer/components/ui/card'
import { useEventsConnected } from '@renderer/lib/events'
import { queryKeys, useCameras, useHealth } from '@renderer/lib/queries'

/** Backend version, event connection and all cameras found. */
export function SystemCard(): React.JSX.Element {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const health = useHealth()
  const cameras = useCameras()
  const eventsConnected = useEventsConnected()

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{t('system.title')}</CardTitle>
        <CardDescription>
          {health.data
            ? t('system.version', { version: health.data.version })
            : t('system.loading')}
          {' · '}
          {eventsConnected ? t('system.eventsLive') : t('system.eventsOffline')}
        </CardDescription>
        <CardAction>
          <Button
            variant="outline"
            size="sm"
            disabled={cameras.isFetching}
            onClick={() => queryClient.invalidateQueries({ queryKey: queryKeys.cameras })}
          >
            {cameras.isFetching ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            {t('system.rescan')}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        {cameras.error && <p className="text-sm text-destructive">{cameras.error.message}</p>}
        {cameras.data?.cameras.length === 0 && (
          <p className="text-sm text-muted-foreground">{t('system.noCameras')}</p>
        )}
        {cameras.data?.cameras.map((cam) => (
          <div
            key={`${cam.backend}-${cam.id}-${cam.path ?? ''}`}
            className="flex items-center gap-3 rounded-md border bg-background/40 px-3 py-2"
          >
            <Camera className="size-4 text-muted-foreground" />
            <span className="flex-1 truncate text-sm">{cam.name}</span>
            {cam.in_use && (
              <Badge variant="outline" className="border-primary/40 text-primary">
                {t('system.inUse')}
              </Badge>
            )}
            <Badge variant="secondary">{cam.backend_label}</Badge>
          </div>
        ))}
        {cameras.data?.backends
          .filter((b) => !b.available)
          .map((b) => (
            <p key={b.name} className="text-xs text-muted-foreground">
              {t('system.backendUnavailable', { name: b.label, reason: b.reason })}
            </p>
          ))}
      </CardContent>
    </Card>
  )
}
