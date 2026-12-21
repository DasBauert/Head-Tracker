import { Info } from 'lucide-react'

import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '@renderer/components/ui/tooltip'
import { groupFields, groupId, type FieldDef } from '@renderer/lib/schema'
import { cn } from '@renderer/lib/utils'
import type { Variant } from '@renderer/nav'
import { ApplyBadge } from './ApplyBadge'
import { FieldControl } from './FieldControl'

/**
 * Form from the settings schema: one card per group, one row per field (title,
 * description, live/restart, input, error). Changed fields are marked cyan on
 * the left.
 */
export function SchemaForm({
  variant,
  fields,
  values,
  dirty,
  errors,
  onChange
}: {
  variant: Variant
  fields: FieldDef[]
  values: Record<string, unknown>
  dirty: Set<string>
  errors: Record<string, string>
  onChange: (key: string, value: unknown) => void
}): React.JSX.Element {
  return (
    <div className="flex flex-col gap-6">
      {groupFields(fields).map(({ group, fields: groupFieldList }) => (
        <Card key={group} id={groupId(group)} className="scroll-mt-4 gap-0 py-0">
          <CardHeader className="border-b py-4 [.border-b]:pb-4">
            <CardTitle className="text-sm">{group}</CardTitle>
          </CardHeader>
          <CardContent className="divide-y px-0">
            {groupFieldList.map((field) => {
              // error on the field itself or on a subfield (e.g. camera_a.exposure)
              const error = Object.entries(errors).find(
                ([path]) => path === field.key || path.startsWith(`${field.key}.`)
              )?.[1]
              const wide = field.kind === 'camera'
              return (
                <div
                  key={field.key}
                  className={cn(
                    'relative grid gap-x-6 gap-y-3 px-6 py-4',
                    wide ? 'grid-cols-1' : 'grid-cols-[minmax(12rem,18rem)_1fr] items-center'
                  )}
                >
                  {dirty.has(field.key) && (
                    <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-primary" />
                  )}
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="text-sm font-medium">{field.title}</span>
                    {field.description && (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Info className="size-3.5 shrink-0 text-muted-foreground/70" />
                        </TooltipTrigger>
                        <TooltipContent className="max-w-xs">{field.description}</TooltipContent>
                      </Tooltip>
                    )}
                    <ApplyBadge mode={field.apply} />
                  </div>
                  <div className="min-w-0">
                    <FieldControl
                      variant={variant}
                      field={field}
                      value={values[field.key]}
                      values={values}
                      invalid={Boolean(error)}
                      onChange={(v) => onChange(field.key, v)}
                    />
                    {error && <p className="mt-1.5 text-xs text-destructive">{error}</p>}
                  </div>
                </div>
              )
            })}
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
