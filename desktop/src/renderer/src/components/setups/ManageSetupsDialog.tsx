import { useState } from 'react'
import { Check, Pencil, Trash2, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Badge } from '@renderer/components/ui/badge'
import { Button } from '@renderer/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle
} from '@renderer/components/ui/dialog'
import { Input } from '@renderer/components/ui/input'
import {
  useActivateSetup,
  useDeleteSetup,
  useRenameSetup,
  useSetups,
  type SetupInfo
} from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

const formatDate = (iso?: string | null): string =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '–'

/** All setups of the variant: activate, rename, delete. */
export function ManageSetupsDialog({
  variant,
  open,
  onOpenChange
}: {
  variant: Variant
  open: boolean
  onOpenChange: (open: boolean) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const data = useSetups(variant).data
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t('setups.manageTitle')}</DialogTitle>
          <DialogDescription>{t(`setups.explain.${variant}`)}</DialogDescription>
        </DialogHeader>
        <div className="flex max-h-[60vh] flex-col gap-2 overflow-y-auto">
          {data?.setups.map((s) => (
            <SetupRow key={s.id} variant={variant} setup={s} active={data.active === s.id} />
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}

function SetupRow({
  variant,
  setup,
  active
}: {
  variant: Variant
  setup: SetupInfo
  active: boolean
}): React.JSX.Element {
  const { t } = useTranslation()
  const activate = useActivateSetup(variant)
  const rename = useRenameSetup(variant)
  const remove = useDeleteSetup(variant)
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(setup.name)
  const [armed, setArmed] = useState(false)
  const onError = (err: Error): void => void toast.error(err.message)

  return (
    <div className="flex items-center gap-3 rounded-lg border bg-card p-3">
      <div className="min-w-0 flex-1">
        {editing ? (
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              rename.mutate({ id: setup.id, name }, { onSuccess: () => setEditing(false), onError })
            }}
          >
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="h-8"
              autoFocus
            />
            <Button size="icon" variant="ghost" className="size-8" type="submit">
              <Check />
            </Button>
            <Button
              size="icon"
              variant="ghost"
              className="size-8"
              type="button"
              onClick={() => setEditing(false)}
            >
              <X />
            </Button>
          </form>
        ) : (
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-medium">{setup.name}</span>
            {active && <Badge>{t('setups.active')}</Badge>}
          </div>
        )}
        <p className="text-xs text-muted-foreground">
          {t('setups.updated', { date: formatDate(setup.updated ?? setup.created) })}
        </p>
      </div>
      {!editing && (
        <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
          <Pencil />
          {t('setups.rename')}
        </Button>
      )}
      <Button
        size="sm"
        variant={armed ? 'destructive' : 'ghost'}
        onClick={() => (armed ? remove.mutate(setup.id, { onError }) : setArmed(true))}
        onBlur={() => setArmed(false)}
      >
        <Trash2 />
        {armed ? t('setups.confirmDelete') : t('setups.delete')}
      </Button>
      {!active && (
        <Button
          size="sm"
          variant="secondary"
          onClick={() => activate.mutate(setup.id, { onError })}
        >
          {t('setups.activate')}
        </Button>
      )}
    </div>
  )
}
