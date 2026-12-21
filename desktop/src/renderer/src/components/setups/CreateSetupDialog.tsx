import { useState } from 'react'
import { Loader2, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { Button } from '@renderer/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle
} from '@renderer/components/ui/dialog'
import { Input } from '@renderer/components/ui/input'
import { Label } from '@renderer/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { useCreateSetup, useSetups } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

const EMPTY = '__empty__'

/** "Create new setup" form: name, optionally as a copy of an existing one. Continues on the first setup page. */
export function CreateSetupForm({
  variant,
  onCreated,
  autoFocus
}: {
  variant: Variant
  onCreated?: () => void
  autoFocus?: boolean
}): React.JSX.Element {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const setups = useSetups(variant).data
  const create = useCreateSetup(variant)
  const [name, setName] = useState('')
  const [copyFrom, setCopyFrom] = useState(EMPTY)
  const existing = setups?.setups ?? []

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault()
        // not the callback of mutate(): the first setup unmounts this form before it would run
        create
          .mutateAsync({ name, copy_from: copyFrom === EMPTY ? null : copyFrom })
          .then(() => {
            onCreated?.()
            navigate(`/${variant}/cameras`)
          })
          .catch(() => {}) // shown from create.error
      }}
    >
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="setup-name">{t('setups.name')}</Label>
        <Input
          id="setup-name"
          value={name}
          autoFocus={autoFocus}
          placeholder={t('setups.namePlaceholder')}
          onChange={(e) => setName(e.target.value)}
        />
      </div>
      {existing.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <Label>{t('setups.startFrom')}</Label>
          <Select value={copyFrom} onValueChange={setCopyFrom}>
            <SelectTrigger className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={EMPTY}>{t('setups.startEmpty')}</SelectItem>
              {existing.map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  {t('setups.copyOf', { name: s.name })}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">{t('setups.startHint')}</p>
        </div>
      )}
      {create.error && <p className="text-sm text-destructive">{create.error.message}</p>}
      <Button type="submit" disabled={!name.trim() || create.isPending} className="self-end">
        {create.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
        {t('setups.create')}
      </Button>
    </form>
  )
}

export function CreateSetupDialog({
  variant,
  open,
  onOpenChange
}: {
  variant: Variant
  open: boolean
  onOpenChange: (open: boolean) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('setups.createTitle')}</DialogTitle>
          <DialogDescription>{t(`setups.explain.${variant}`)}</DialogDescription>
        </DialogHeader>
        {open && (
          <CreateSetupForm variant={variant} autoFocus onCreated={() => onOpenChange(false)} />
        )}
        <DialogFooter />
      </DialogContent>
    </Dialog>
  )
}
