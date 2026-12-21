import { FolderPlus } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { CreateSetupForm } from '@renderer/components/setups/CreateSetupDialog'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { useActivateSetup, useSetups } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

/**
 * No (active) setup for this variant yet: everything else works inside a
 * setup, so create one first - or pick an existing one.
 */
export function FirstSetupPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const data = useSetups(variant).data
  const activate = useActivateSetup(variant)
  const existing = data?.setups ?? []

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-5 p-6 pt-16">
      <div className="flex flex-col items-center gap-3 text-center">
        <div className="flex size-12 items-center justify-center rounded-xl bg-primary/15 text-primary ring-1 ring-primary/30">
          <FolderPlus className="size-6" />
        </div>
        <h1 className="text-xl font-semibold">
          {t(existing.length ? 'setups.chooseTitle' : 'setups.firstTitle')}
        </h1>
        <p className="text-sm text-muted-foreground">{t(`setups.explain.${variant}`)}</p>
      </div>
      {existing.length > 0 && (
        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-sm">{t('setups.existing')}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {existing.map((s) => (
              <Button
                key={s.id}
                variant="outline"
                className="justify-start"
                onClick={() => activate.mutate(s.id)}
              >
                {s.name}
              </Button>
            ))}
          </CardContent>
        </Card>
      )}
      <Card className="gap-3">
        <CardHeader>
          <CardTitle className="text-sm">{t('setups.createTitle')}</CardTitle>
        </CardHeader>
        <CardContent>
          <CreateSetupForm variant={variant} autoFocus />
        </CardContent>
      </Card>
    </div>
  )
}
