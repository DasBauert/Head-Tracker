import { FlaskConical } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Card, CardContent } from '@renderer/components/ui/card'
import { Switch } from '@renderer/components/ui/switch'
import { useSettings, useUpdateSettings } from '@renderer/lib/queries'
import { cn } from '@renderer/lib/utils'

export interface AdaptiveHsvStatus {
  mode: 'near' | 'full' | 'lost'
  lower: [number, number, number] | null
  upper: [number, number, number] | null
}

const MODE_STYLE = {
  near: 'text-success',
  full: 'text-warning',
  lost: 'text-destructive'
}

/**
 * EXPERIMENTAL test mode: switch and live state of the colour range that follows
 * the marker. To remove it see backend/ps3eye/dual/adaptive_hsv.py.
 */
export function AdaptiveHsvTest({
  status
}: {
  status: Record<string, AdaptiveHsvStatus> | null | undefined
}): React.JSX.Element {
  const { t } = useTranslation()
  const settings = useSettings('dual').data
  const update = useUpdateSettings('dual')
  const on = settings?.adaptive_hsv_test ?? false

  return (
    <Card className="py-3">
      <CardContent className="flex flex-col gap-2 px-4">
        <label className="flex items-center gap-3 text-sm">
          <FlaskConical className="size-4 text-muted-foreground" />
          <span className="flex-1">{t('tracking.adaptiveTitle')}</span>
          <Switch
            checked={on}
            disabled={!settings || update.isPending}
            onCheckedChange={(adaptive_hsv_test) =>
              update.mutate({ adaptive_hsv_test }, { onError: (err) => toast.error(err.message) })
            }
          />
        </label>
        <p className="text-xs text-muted-foreground">{t('tracking.adaptiveHint')}</p>
        {on && status && (
          <div className="grid grid-cols-1 gap-x-6 gap-y-1 font-mono text-xs lg:grid-cols-2">
            {Object.entries(status).map(([key, s]) => (
              <div key={key} className="flex justify-between gap-3">
                <span className="text-muted-foreground">{t(`tracking.adaptiveKey.${key}`)}</span>
                <span>
                  <span className={cn('mr-2', MODE_STYLE[s.mode])}>
                    {t(`tracking.adaptiveMode.${s.mode}`)}
                  </span>
                  {s.lower && s.upper ? `${s.lower.join(' ')} – ${s.upper.join(' ')}` : '–'}
                </span>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
