import { useEffect, useRef } from 'react'

import {
  useSession,
  useStartSession,
  useStopSession,
  type SessionStatus
} from '@renderer/lib/queries'

export const CAPTURE_STEPS = ['intrinsic_a', 'intrinsic_b', 'stereo'] as const
export type CalibrationStep = (typeof CAPTURE_STEPS)[number] | 'world' | 'review'

/**
 * Keeps the matching session running for the current wizard step:
 * checkerboard capture (steps 1-3) or preview (world origin, review). Switching
 * between steps replaces the session directly; it is only stopped when leaving
 * the calibration page (otherwise a "stop" of the old step could overtake the
 * start of the new one). Tracking or the other variant are only replaced on
 * request (takeOver).
 */
export function useStepSession(step: CalibrationStep): {
  session: SessionStatus | null
  blockedBy: SessionStatus | null
  takeOver: () => void
} {
  const session = useSession()
  const start = useStartSession()
  const stop = useStopSession()
  const capture = (CAPTURE_STEPS as readonly string[]).includes(step)
  const wanted = capture
    ? { variant: 'dual' as const, kind: 'calibrate', params: { step } }
    : { variant: 'dual' as const, kind: 'preview', params: {} }

  const current = session.data && session.data.state !== 'stopped' ? session.data : null
  const matches =
    current &&
    current.state !== 'error' &&
    current.variant === 'dual' &&
    current.kind === wanted.kind &&
    (!capture || current.params?.step === step)
  // tracking of the same variant delivers images for world origin/review just as well
  const usableForPreview =
    !capture &&
    current?.variant === 'dual' &&
    current.kind === 'track' &&
    current.state === 'running'
  const mine = matches || usableForPreview ? current : null
  const replaceable =
    !current ||
    current.state === 'error' ||
    (current.variant === 'dual' && ['preview', 'calibrate'].includes(current.kind))
  const blockedBy = !mine && !replaceable ? current : null

  const { mutate: startMutate, isPending } = start
  const shouldStart = session.isSuccess && !mine && replaceable
  const key = `${wanted.kind}:${step}`
  useEffect(() => {
    if (shouldStart && !isPending) startMutate({ ...wanted, replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- wanted is covered by key
  }, [shouldStart, isPending, startMutate, key])

  // when leaving the page: stop our own capture/preview (tracking stays)
  const latest = useRef(current)
  useEffect(() => {
    latest.current = current
  })
  const { mutate: stopMutate } = stop
  useEffect(
    () => () => {
      const s = latest.current
      if (s && s.variant === 'dual' && (s.kind === 'calibrate' || s.kind === 'preview'))
        stopMutate()
    },
    [stopMutate]
  )

  return {
    session: mine,
    blockedBy,
    takeOver: () => startMutate({ ...wanted, replace: true })
  }
}
