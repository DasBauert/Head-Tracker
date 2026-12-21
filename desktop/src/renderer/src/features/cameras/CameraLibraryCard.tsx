import { BookMarked } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useCameraLibrary } from '@renderer/lib/queries'

/**
 * Known cameras: which setup already has intrinsics for which camera. If a
 * uniquely identified camera is selected, its intrinsics are copied
 * automatically. Deleting happens via the respective setup.
 */
export function CameraLibraryCard(): React.JSX.Element {
  const { t } = useTranslation()
  const library = useCameraLibrary()

  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm">
          <BookMarked className="size-4" />
          {t('library.title')}
        </CardTitle>
        <p className="text-xs text-muted-foreground">{t('library.description')}</p>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {library.data?.length === 0 && (
          <p className="text-sm text-muted-foreground">{t('library.empty')}</p>
        )}
        {library.data?.map((cam) => (
          <div key={cam.uid} className="flex flex-col gap-1.5">
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-medium">{cam.name}</span>
              <span className="selectable truncate font-mono text-[11px] text-muted-foreground">
                {cam.uid}
              </span>
              {!cam.stable && (
                <span className="text-[11px] text-warning">{t('library.notUnique')}</span>
              )}
            </div>
            {cam.intrinsics.map((e, i) => (
              <div
                key={i}
                className="flex items-center gap-3 rounded-md border px-3 py-1.5 font-mono text-xs"
              >
                <span className="w-20">{e.size}</span>
                <span className="text-muted-foreground">f {e.focal_px.toFixed(0)} px</span>
                {e.rms != null && (
                  <span className="text-muted-foreground">
                    {t('library.rms', { rms: e.rms.toFixed(2) })}
                  </span>
                )}
                <span className="text-muted-foreground">
                  {t(`library.method.${e.method}`, { defaultValue: e.method })}
                </span>
                <span className="ml-auto truncate font-sans text-muted-foreground">
                  {t('library.inSetup', {
                    setup: e.setup_name,
                    variant: t(`variants.${e.variant}`)
                  })}
                </span>
              </div>
            ))}
          </div>
        ))}
      </CardContent>
    </Card>
  )
}
