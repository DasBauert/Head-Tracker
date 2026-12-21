import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
  Select,
  SelectContent,
  SelectItem,
  SelectSeparator,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { useActivateSetup, useSetups } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'
import { CreateSetupDialog } from './CreateSetupDialog'
import { ManageSetupsDialog } from './ManageSetupsDialog'

const NEW = '__new__'
const MANAGE = '__manage__'

/**
 * Selection of the active setup (sidebar, below the variant switch), plus
 * "New setup..." and "Manage setups...".
 */
export function SetupSwitcher({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const data = useSetups(variant).data
  const activate = useActivateSetup(variant)
  const [dialog, setDialog] = useState<'new' | 'manage' | null>(null)

  return (
    <>
      <Select
        value={data?.active ?? ''}
        onValueChange={(v) => {
          if (v === NEW) setDialog('new')
          else if (v === MANAGE) setDialog('manage')
          else activate.mutate(v)
        }}
      >
        <SelectTrigger
          size="sm"
          className="w-full group-data-[collapsible=icon]:hidden"
          title={t('setups.switchHint')}
        >
          <span className="shrink-0 text-xs text-muted-foreground">{t('setups.label')}</span>
          <SelectValue placeholder={t('setups.none')} />
        </SelectTrigger>
        <SelectContent>
          {data?.setups.map((s) => (
            <SelectItem key={s.id} value={s.id}>
              {s.name}
            </SelectItem>
          ))}
          {data && data.setups.length > 0 && <SelectSeparator />}
          <SelectItem value={NEW}>{t('setups.newItem')}</SelectItem>
          {data && data.setups.length > 0 && (
            <SelectItem value={MANAGE}>{t('setups.manageItem')}</SelectItem>
          )}
        </SelectContent>
      </Select>
      <CreateSetupDialog
        variant={variant}
        open={dialog === 'new'}
        onOpenChange={(o) => setDialog(o ? 'new' : null)}
      />
      <ManageSetupsDialog
        variant={variant}
        open={dialog === 'manage'}
        onOpenChange={(o) => setDialog(o ? 'manage' : null)}
      />
    </>
  )
}
