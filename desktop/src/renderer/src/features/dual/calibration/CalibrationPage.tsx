import { useState } from 'react'
import { AlertTriangle, BookMarked } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { HelpButton } from '@renderer/components/layout/HelpButton'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Button } from '@renderer/components/ui/button'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { Stepper } from '@renderer/components/wizard/Stepper'
import type { Schemas } from '@renderer/lib/api'
import { useCalibrationStatus, useImportSections } from '@renderer/lib/queries'
import { CaptureStep } from './CaptureStep'
import { ReviewStep } from './ReviewStep'
import { useStepSession, type CalibrationStep } from './useStepSession'
import { WorldStep } from './WorldStep'

const ORDER: CalibrationStep[] = ['intrinsic_a', 'intrinsic_b', 'stereo', 'world', 'review']

/**
 * Setup step 2: calibration wizard - every step can be chosen on its own.
 * Starts at the first step that is still open.
 */
export function CalibrationPage(): React.JSX.Element {
  const { t } = useTranslation()
  const status = useCalibrationStatus()
  const [chosen, setChosen] = useState<CalibrationStep | null>(null)
  const s = status.data
  const firstOpen: CalibrationStep = !s
    ? 'intrinsic_a'
    : !s.intrinsic_a
      ? 'intrinsic_a'
      : !s.intrinsic_b
        ? 'intrinsic_b'
        : !s.stereo
          ? 'stereo'
          : 'review'
  const step = chosen ?? firstOpen
  const { session, blockedBy, takeOver } = useStepSession(step)
  // intrinsics step: where this camera's intrinsics come from or could come from
  const knownRole = step === 'intrinsic_a' ? 'a' : step === 'intrinsic_b' ? 'b' : null
  const cam = knownRole ? s?.cameras?.[knownRole] : undefined
  const helpId = `dual-calibration-${step}`
  const next = (): void => setChosen(ORDER[Math.min(ORDER.indexOf(step) + 1, ORDER.length - 1)])

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.calibration.title')}
        description={t('calibration.description')}
        helpId={helpId}
      />
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <Stepper
            current={step}
            onSelect={setChosen}
            steps={ORDER.map((id) => ({
              id,
              label: t(`calibration.steps.${id}`),
              done: id === 'review' ? false : Boolean(s?.[id as keyof typeof s])
            }))}
          />
        </div>
        <HelpButton id={helpId} labeled />
      </div>
      {blockedBy && (
        <div className="flex items-center gap-3 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
          <span className="flex-1">{t('calibration.blocked', { label: blockedBy.label })}</span>
          <Button size="sm" variant="outline" onClick={takeOver}>
            {t('calibration.takeOver', { label: blockedBy.label })}
          </Button>
        </div>
      )}
      {s?.stereo_other_cameras && (
        <Notice tone="warn" icon={AlertTriangle}>
          {t('calibration.stereoOtherCameras')}
        </Notice>
      )}
      {knownRole && cam && <IntrinsicsNotice role={knownRole} cam={cam} />}
      {(step === 'intrinsic_a' || step === 'intrinsic_b' || step === 'stereo') && (
        <CaptureStep key={step} step={step} session={session} onApplied={next} />
      )}
      {step === 'world' &&
        (s?.stereo ? (
          <WorldStep session={session} status={s} onApplied={() => setChosen('review')} />
        ) : (
          <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
            {t('world.needsStereo')}
          </p>
        ))}
      {step === 'review' && <ReviewStep session={session} status={s} />}
    </div>
  )
}

function IntrinsicsNotice({
  role,
  cam
}: {
  role: 'a' | 'b'
  cam: Schemas['RoleCamera']
}): React.JSX.Element | null {
  const { t } = useTranslation()
  const importSections = useImportSections('dual')
  if (cam.own && cam.from_setup)
    return (
      <Notice tone="good" icon={BookMarked}>
        {t('calibration.autoLoaded', { setup: cam.from_setup })}
      </Notice>
    )
  if (!cam.own && cam.other_setup && cam.other_setup_id)
    return (
      <Notice tone="info" icon={BookMarked}>
        {t(cam.stable ? 'calibration.otherSetupHas' : 'calibration.otherSetupHasUnstable', {
          setup: cam.other_setup
        })}{' '}
        <Button
          size="sm"
          variant="outline"
          className="ml-2 h-7"
          disabled={importSections.isPending}
          onClick={() =>
            importSections.mutate(
              { source: cam.other_setup_id!, sections: [`intrinsics_${role}`] },
              { onError: (err) => toast.error(err.message) }
            )
          }
        >
          {t('calibration.useThem')}
        </Button>
      </Notice>
    )
  return null
}
