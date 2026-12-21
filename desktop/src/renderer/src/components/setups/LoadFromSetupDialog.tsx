import { useState } from 'react'
import { Copy, Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Button } from '@renderer/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger
} from '@renderer/components/ui/dialog'
import { Label } from '@renderer/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { Switch } from '@renderer/components/ui/switch'
import { useImportSections, useSetups } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

/**
 * "Load from another setup": copy chosen sections (e.g. intrinsics A, marker
 * colours) from another setup into the active one. sections = which sections
 * this page offers; only what the source setup contains is offered.
 */
export function LoadFromSetupDialog({
  variant,
  sections,
  size = 'default'
}: {
  variant: Variant
  sections: string[]
  size?: 'default' | 'sm'
}): React.JSX.Element | null {
  const { t } = useTranslation()
  const data = useSetups(variant).data
  const importSections = useImportSections(variant)
  const [open, setOpen] = useState(false)
  const others = (data?.setups ?? []).filter(
    (s) => s.id !== data?.active && s.sections.some((x) => sections.includes(x))
  )
  const [source, setSource] = useState<string | null>(null)
  const [chosen, setChosen] = useState<string[]>(sections)
  const src = others.find((s) => s.id === source) ?? others[0]
  const available = sections.filter((x) => src?.sections.includes(x))
  const selected = chosen.filter((x) => available.includes(x))
  if (!data?.active) return null

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o)
        if (o) setChosen(sections)
      }}
    >
      <DialogTrigger asChild>
        <Button
          variant="outline"
          size={size}
          disabled={others.length === 0}
          title={others.length === 0 ? t('setups.noOthers') : undefined}
        >
          <Copy />
          {t('setups.loadFrom')}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('setups.loadFrom')}</DialogTitle>
          <DialogDescription>{t('setups.loadFromHint')}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-1.5">
          <Label>{t('setups.source')}</Label>
          <Select value={src?.id ?? ''} onValueChange={setSource}>
            <SelectTrigger className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {others.map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-2">
          <Label>{t('setups.what')}</Label>
          {sections.map((sec) => {
            const has = available.includes(sec)
            return (
              <label
                key={sec}
                className={`flex items-center justify-between gap-3 rounded-md border px-3 py-2 text-sm ${has ? '' : 'opacity-50'}`}
              >
                <span>
                  {t(`setups.sections.${sec}`)}
                  {!has && (
                    <span className="ml-2 text-xs text-muted-foreground">
                      {t('setups.notInSource')}
                    </span>
                  )}
                </span>
                <Switch
                  checked={has && chosen.includes(sec)}
                  disabled={!has}
                  onCheckedChange={(on) =>
                    setChosen((c) => (on ? [...c, sec] : c.filter((x) => x !== sec)))
                  }
                />
              </label>
            )
          })}
        </div>
        <DialogFooter>
          <Button
            disabled={!src || selected.length === 0 || importSections.isPending}
            onClick={() =>
              importSections.mutate(
                { source: src!.id, sections: selected },
                {
                  onSuccess: () => {
                    toast.success(t('setups.loaded', { name: src!.name }))
                    setOpen(false)
                  },
                  onError: (err) => toast.error(err.message)
                }
              )
            }
          >
            {importSections.isPending && <Loader2 className="animate-spin" />}
            {t('setups.loadSelected', { count: selected.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
