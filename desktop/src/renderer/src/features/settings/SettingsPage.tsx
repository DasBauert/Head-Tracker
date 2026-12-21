import { useMemo, useState } from 'react'
import { Loader2, RotateCcw, Save, Undo2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { SchemaForm } from '@renderer/components/settings/SchemaForm'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger
} from '@renderer/components/ui/alert-dialog'
import { Button } from '@renderer/components/ui/button'
import { ApiError } from '@renderer/lib/api'
import {
  useResetSettings,
  useSettings,
  useSettingsSchema,
  useUpdateSettings
} from '@renderer/lib/queries'
import { fieldsOf, groupFields, groupId, sameValue, type JsonSchema } from '@renderer/lib/schema'
import type { Variant } from '@renderer/nav'

type Values = Record<string, unknown>

/**
 * All settings of a variant. Changes collect in a draft and only go to the
 * backend with "Save" (only the changed fields). If the state in the backend
 * changes (e.g. through a tool), an unchanged draft follows automatically.
 */
export function SettingsPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const settings = useSettings(variant)
  const schema = useSettingsSchema(variant)
  const update = useUpdateSettings(variant)
  const reset = useResetSettings(variant)

  const server = useMemo(() => (settings.data ?? {}) as Values, [settings.data])
  // only the fields changed here - everything else always comes fresh from the backend
  const [overrides, setOverrides] = useState<Values>({})
  const [errors, setErrors] = useState<Record<string, string>>({})

  const fields = useMemo(
    () => (schema.data ? fieldsOf(schema.data as JsonSchema) : []),
    [schema.data]
  )
  const values = useMemo(() => ({ ...server, ...overrides }), [server, overrides])
  const dirty = useMemo(
    () => new Set(Object.keys(overrides).filter((k) => !sameValue(overrides[k], server[k]))),
    [overrides, server]
  )

  const change = (key: string, value: unknown): void => {
    setOverrides({ ...overrides, [key]: value })
    if (errors[key] || Object.keys(errors).some((p) => p.startsWith(`${key}.`))) {
      setErrors(
        Object.fromEntries(
          Object.entries(errors).filter(([p]) => p !== key && !p.startsWith(`${key}.`))
        )
      )
    }
  }

  const save = async (): Promise<void> => {
    const changes = Object.fromEntries([...dirty].map((k) => [k, values[k]]))
    try {
      await update.mutateAsync(changes as never)
      setOverrides({})
      setErrors({})
      const needsRestart = fields.some(
        (f) => dirty.has(f.key) && (f.apply === 'restart' || f.apply === 'mixed')
      )
      toast.success(t('settings.saved'), {
        description: needsRestart ? t('settings.savedRestartHint') : undefined
      })
    } catch (err) {
      if (err instanceof ApiError && err.status === 422) {
        setErrors(err.fieldErrors)
        const general = err.fieldErrors['']
        toast.error(t('settings.invalid'), { description: general })
      } else {
        toast.error(t('settings.saveFailed'), { description: String(err) })
      }
    }
  }

  const revert = (): void => {
    setOverrides({})
    setErrors({})
  }

  const resetDefaults = async (): Promise<void> => {
    await reset.mutateAsync()
    revert()
    toast.success(t('settings.resetDone'))
  }

  if (settings.isLoading || schema.isLoading) {
    return (
      <div className="flex h-full items-center justify-center text-muted-foreground">
        <Loader2 className="size-5 animate-spin" />
      </div>
    )
  }

  const generalError = errors['']

  return (
    <div className="mx-auto flex max-w-6xl gap-8 p-6">
      {/* group navigation */}
      <nav className="sticky top-6 hidden h-fit w-44 shrink-0 flex-col gap-0.5 lg:flex">
        {groupFields(fields).map(({ group, fields: list }) => {
          const changed = list.some((f) => dirty.has(f.key))
          return (
            <a
              key={group}
              href={`#${groupId(group)}`}
              onClick={(e) => {
                e.preventDefault() // HashRouter: no hash change, just scroll
                document.getElementById(groupId(group))?.scrollIntoView({ behavior: 'smooth' })
              }}
              className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-muted-foreground hover:bg-accent hover:text-foreground"
            >
              <span className="flex-1 truncate">{group}</span>
              {changed && <span className="size-1.5 rounded-full bg-primary" />}
            </a>
          )
        })}
      </nav>

      <div className="flex min-w-0 flex-1 flex-col gap-6">
        <PageHeader
          title={t('pages.settings.title')}
          description={t('settings.description', { variant: t(`variants.${variant}`) })}
          actions={
            <>
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="ghost" size="sm" disabled={reset.isPending}>
                    <RotateCcw />
                    {t('settings.resetDefaults')}
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>{t('settings.resetTitle')}</AlertDialogTitle>
                    <AlertDialogDescription>{t('settings.resetBody')}</AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
                    <AlertDialogAction onClick={resetDefaults}>
                      {t('settings.resetConfirm')}
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
              <Button variant="outline" size="sm" disabled={dirty.size === 0} onClick={revert}>
                <Undo2 />
                {t('settings.revert')}
              </Button>
              <Button size="sm" disabled={dirty.size === 0 || update.isPending} onClick={save}>
                {update.isPending ? <Loader2 className="animate-spin" /> : <Save />}
                {dirty.size > 0
                  ? t('settings.saveCount', { count: dirty.size })
                  : t('settings.save')}
              </Button>
            </>
          }
        />
        {generalError && (
          <p className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            {generalError}
          </p>
        )}
        <SchemaForm
          variant={variant}
          fields={fields}
          values={values}
          dirty={dirty}
          errors={errors}
          onChange={change}
        />
      </div>
    </div>
  )
}
