import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import type { Variant } from '@renderer/nav'
import { useSettings, useUpdateSettings, type SettingsOf } from './queries'

/**
 * A settings field that is saved immediately without "Save" - for setup pages
 * with a live preview. The display follows the input immediately; saving is
 * debounced (sliders do not send every intermediate value). If the backend
 * rejects it, the value jumps back and a message appears.
 */
export function useLiveSetting<V extends Variant, K extends keyof SettingsOf<V> & string>(
  variant: V,
  key: K,
  delayMs = 150
): [SettingsOf<V>[K] | undefined, (value: SettingsOf<V>[K]) => void] {
  const server = useSettings(variant).data?.[key]
  const update = useUpdateSettings(variant)
  const [local, setLocal] = useState<SettingsOf<V>[K] | undefined>(undefined)
  // another field (e.g. marker A -> B): discard the local display of the previous field
  const [localKey, setLocalKey] = useState(key)
  if (localKey !== key) {
    setLocalKey(key)
    setLocal(undefined)
  }
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const version = useRef(0) // only the latest input may clear the local display

  useEffect(() => () => clearTimeout(timer.current), [])

  const set = (value: SettingsOf<V>[K]): void => {
    setLocal(value)
    const v = ++version.current
    clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      update.mutate({ [key]: value } as unknown as Partial<SettingsOf<V>>, {
        onSettled: () => {
          if (v === version.current) setLocal(undefined)
        },
        onError: (err) => {
          const messages = Object.values(err.fieldErrors)
          toast.error(messages[0] ?? err.message)
        }
      })
    }, delayMs)
  }

  return [local ?? server, set]
}
