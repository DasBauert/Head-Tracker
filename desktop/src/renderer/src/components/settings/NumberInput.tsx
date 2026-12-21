import { useState } from 'react'

import { Input } from '@renderer/components/ui/input'
import { numberError, type JsonSchema } from '@renderer/lib/schema'
import { cn } from '@renderer/lib/utils'

/**
 * Number input with its own text state: intermediate states like "-" or "1."
 * stay typeable, only a valid number goes out (or null for an empty nullable
 * field). Invalid input is marked red.
 */
export function NumberInput({
  value,
  onChange,
  schema,
  nullable = false,
  placeholder,
  className,
  invalid,
  ...rest
}: {
  value: number | null
  onChange: (value: number | null) => void
  schema: JsonSchema
  nullable?: boolean
  placeholder?: string
  className?: string
  invalid?: boolean
} & Omit<React.ComponentProps<'input'>, 'value' | 'onChange'>): React.JSX.Element {
  const shown = value === null ? '' : String(value)
  const [text, setText] = useState(shown)
  const [lastValue, setLastValue] = useState(value)
  const [localError, setLocalError] = useState<string | null>(null)

  // value changed from outside (revert, server update): update the text
  if (value !== lastValue) {
    setLastValue(value)
    setText(shown)
    setLocalError(null)
  }

  const handle = (raw: string): void => {
    setText(raw)
    if (raw.trim() === '') {
      if (nullable) {
        setLocalError(null)
        setLastValue(null)
        onChange(null)
      } else {
        setLocalError('required')
      }
      return
    }
    const n = Number(raw.replace(',', '.'))
    if (Number.isNaN(n)) {
      setLocalError('number')
      return
    }
    const err = numberError(schema, n)
    setLocalError(err)
    setLastValue(n)
    onChange(n)
  }

  return (
    <Input
      {...rest}
      inputMode={schema.type === 'integer' ? 'numeric' : 'decimal'}
      value={text}
      placeholder={placeholder}
      title={localError ?? undefined}
      aria-invalid={Boolean(localError) || invalid}
      onChange={(e) => handle(e.target.value)}
      className={cn('font-mono tabular-nums', className)}
    />
  )
}
