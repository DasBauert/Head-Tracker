import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle
} from '@renderer/components/ui/alert-dialog'
import type { Variant } from '@renderer/nav'
import { ApiError } from './api'
import { useSession, useStartSession, useStopSession, type SessionStatus } from './queries'

export interface Control {
  /** The running session, if it is exactly this one (variant + kind) */
  session: SessionStatus | null
  /** Any other running session */
  other: SessionStatus | null
  starting: boolean
  start: () => void
  stop: () => void
  /** Confirmation dialog "replace the other session?" - render once in the page tree */
  dialog: React.JSX.Element
}

/**
 * Start/stop a session from a page. If another one is already running (e.g.
 * tracking while opening the camera page), the user is asked instead of
 * stopping it silently.
 */
export function useSessionControl(
  variant: Variant,
  kind: string,
  params: Record<string, unknown> = {}
): Control {
  const { t } = useTranslation()
  const session = useSession().data ?? null
  const startMutation = useStartSession()
  const stopMutation = useStopSession()
  const [conflict, setConflict] = useState<SessionStatus | null>(null)

  const active = session && session.state !== 'stopped' ? session : null
  const mine = active && active.kind === kind && active.variant === variant ? active : null
  const other = active && !mine && active.state !== 'error' ? active : null

  const run = (replace: boolean): void => {
    startMutation.mutate(
      { variant, kind, params, replace },
      {
        onError: (err) => {
          if (err instanceof ApiError && err.status === 409) {
            setConflict((err.detail as { current: SessionStatus }).current)
          } else {
            toast.error(t('session.startFailed'), { description: err.message })
          }
        }
      }
    )
  }

  const dialog = (
    <AlertDialog open={conflict !== null} onOpenChange={(open) => !open && setConflict(null)}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t('session.conflictTitle', { label: conflict?.label })}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {t('session.conflictBody', { label: conflict?.label })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              setConflict(null)
              run(true)
            }}
          >
            {t('session.conflictReplace', { label: conflict?.label })}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )

  return {
    session: mine,
    other,
    starting: startMutation.isPending,
    start: () => run(false),
    stop: () => stopMutation.mutate(),
    dialog
  }
}
