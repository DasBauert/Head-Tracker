import { ArrowRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { Button } from '@renderer/components/ui/button'
import { Input } from '@renderer/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { Switch } from '@renderer/components/ui/switch'
import type { CameraConfig, CameraRef, Schemas } from '@renderer/lib/api'
import type { FieldDef } from '@renderer/lib/schema'
import type { Variant } from '@renderer/nav'
import { CameraField } from './CameraField'
import { NumberInput } from './NumberInput'

export interface FieldControlProps {
  variant: Variant
  field: FieldDef
  value: unknown
  onChange: (value: unknown) => void
  invalid?: boolean
  /** All current values - for fields that need to know other fields (camera A/B) */
  values: Record<string, unknown>
}

/** Picks the input element matching the field type from the schema. */
export function FieldControl({
  variant,
  field,
  value,
  onChange,
  invalid,
  values
}: FieldControlProps): React.JSX.Element {
  const { t } = useTranslation()
  const { schema } = field

  switch (field.kind) {
    case 'boolean':
      return <Switch checked={Boolean(value)} onCheckedChange={onChange} aria-invalid={invalid} />

    case 'integer':
    case 'number':
      return (
        <NumberInput
          className="w-40"
          schema={schema}
          value={value as number | null}
          nullable={field.nullable}
          invalid={invalid}
          onChange={onChange}
        />
      )

    case 'string':
      return (
        <Input
          className="w-56 font-mono"
          value={(value as string) ?? ''}
          aria-invalid={invalid}
          onChange={(e) => onChange(e.target.value)}
        />
      )

    case 'enum':
      return (
        <Select value={String(value)} onValueChange={onChange}>
          <SelectTrigger className="w-48" aria-invalid={invalid}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {schema.enum!.map((option) => (
              <SelectItem key={String(option)} value={String(option)}>
                {t(`settings.enum.${String(option)}`, { defaultValue: String(option) })}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )

    case 'tuple': {
      const items = schema.prefixItems ?? []
      const tuple = (value as (number | null)[]) ?? []
      return (
        <div className="flex gap-2">
          {items.map((item, i) => (
            <label key={i} className="flex items-center gap-1.5">
              <span className="w-8 text-right text-xs text-muted-foreground">
                {schema.labels?.[i] ?? i + 1}
              </span>
              <NumberInput
                className="w-20"
                schema={item}
                value={tuple[i] ?? null}
                invalid={invalid}
                onChange={(n) => {
                  const next = [...tuple]
                  next[i] = n
                  onChange(next)
                }}
              />
            </label>
          ))}
        </div>
      )
    }

    case 'camera': {
      // dual: mark the other camera as taken in the dropdown
      const otherKey =
        field.key === 'camera_a' ? 'camera_b' : field.key === 'camera_b' ? 'camera_a' : null
      const other = otherKey ? (values[otherKey] as CameraConfig | undefined)?.device : undefined
      return (
        <CameraField
          value={value as CameraConfig}
          onChange={onChange}
          otherDevice={other as CameraRef | undefined}
        />
      )
    }

    case 'zones': {
      const zones = value as Schemas['ZoneSet']
      const count = zones?.rects?.length ?? 0
      return (
        <div className="flex items-center gap-3">
          <span className="text-sm text-muted-foreground">
            {t('settings.zones', { count })}
            {zones?.size && ` · ${zones.size[0]}×${zones.size[1]}`}
          </span>
          {variant === 'dual' && (
            <Button asChild variant="outline" size="sm">
              <Link to="/dual/exclusion-zones">
                {t('settings.editZones')}
                <ArrowRight />
              </Link>
            </Button>
          )}
        </div>
      )
    }

    case 'rig': {
      const rig = value as Schemas['RigGeometry']
      return (
        <div className="flex items-center gap-3">
          <span className="font-mono text-xs text-muted-foreground">
            {rig?.leds.map((p) => `(${p.join(', ')})`).join(' ')}
          </span>
          <Button asChild variant="outline" size="sm">
            <Link to="/single/rig">
              {t('settings.editRig')}
              <ArrowRight />
            </Link>
          </Button>
        </div>
      )
    }

    default:
      return (
        <code className="text-xs text-muted-foreground selectable">{JSON.stringify(value)}</code>
      )
  }
}
