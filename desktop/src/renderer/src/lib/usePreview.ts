import { useEffect, useRef } from 'react'

import type { Variant } from '@renderer/nav'
import { useSession, useStartSession, useStopSession, type SessionStatus } from './queries'

/**
 * Camera images for setup pages. If a session of the same variant is already
 * running (e.g. tracking), its images are used - nothing is interrupted. If the
 * cameras are free, a preview starts that is stopped again when leaving the
 * page. If the cameras belong to the other variant, the user decides
 * (takeOver).
 */
export function usePreview(variant: Variant): {
  session: SessionStatus | null
  /** a session of the other variant blocks the cameras */
  blockedBy: SessionStatus | null
  takeOver: () => void
} {
  const session = useSession()
  const start = useStartSession()
  const stop = useStopSession()
  const startedHere = useRef(false)
  const current = session.data && session.data.state !== 'stopped' ? session.data : null
  const usable =
    current && current.variant === variant && current.state !== 'error' ? current : null
  const blockedBy =
    current && current.variant !== variant && current.state !== 'error' ? current : null

  // cameras free (or only a failed session) -> start the preview
  const free = session.isSuccess && !usable && !blockedBy
  const { mutate: startMutate, isPending } = start
  useEffect(() => {
    if (free && !isPending) {
      startedHere.current = true
      startMutate({ variant, kind: 'preview', replace: true })
    }
  }, [free, isPending, startMutate, variant])

  // stop our own preview when leaving (tracking etc. stays untouched)
  const latest = useRef(usable)
  useEffect(() => {
    latest.current = usable
  })
  const { mutate: stopMutate } = stop
  useEffect(
    () => () => {
      if (startedHere.current && latest.current?.kind === 'preview') stopMutate()
    },
    [stopMutate]
  )

  return {
    session: usable,
    blockedBy,
    takeOver: () => {
      startedHere.current = true
      startMutate({ variant, kind: 'preview', replace: true })
    }
  }
}
