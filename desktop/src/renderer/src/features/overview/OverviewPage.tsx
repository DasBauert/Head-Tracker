import { AlertTriangle, ArrowRight, Check, CheckCircle2, Circle, Loader2, Play } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Badge } from '@renderer/components/ui/badge'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { usePageText } from '@renderer/i18n/usePageText'
import { useConfirmStep, useSetupStatus, type SetupStep } from '@renderer/lib/queries'
import { cn } from '@renderer/lib/utils'
import type { Variant } from '@renderer/nav'
import { SystemCard } from './SystemCard'

/**
 * Start page per variant: what to do next, the setup checklist (in the
 * recommended order) and - as soon as possible - the way to tracking.
 */
export function OverviewPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const status = useSetupStatus(variant)
  const text = usePageText(variant, 'overview')
  const s = status.data
  const done = s?.steps.filter((x) => x.done).length ?? 0
  const required = s?.steps.filter((x) => !x.optional) ?? []

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-5 p-6">
      <PageHeader title={text.title} description={t(`overview.description.${variant}`)} />

      {status.isLoading && <Loader2 className="size-5 animate-spin text-muted-foreground" />}
      {s && <NextStepCard variant={variant} status={s} />}

      {s && (
        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="flex items-center justify-between text-base">
              {t('overview.checklist')}
              <span className="font-mono text-sm text-muted-foreground">
                {t('overview.progress', { done, total: s.steps.length })}
              </span>
            </CardTitle>
            <div className="h-1.5 overflow-hidden rounded-full bg-muted">
              <div
                className="h-full bg-primary transition-[width]"
                style={{
                  width: `${(required.filter((x) => x.done).length / Math.max(required.length, 1)) * 100}%`
                }}
              />
            </div>
          </CardHeader>
          <CardContent className="flex flex-col gap-1">
            {s.steps.map((step, i) => (
              <StepRow
                key={step.id}
                variant={variant}
                step={step}
                index={i + 1}
                next={s.next_step === step.id}
              />
            ))}
          </CardContent>
        </Card>
      )}

      <SystemCard />
    </div>
  )
}

function NextStepCard({
  variant,
  status
}: {
  variant: Variant
  status: NonNullable<ReturnType<typeof useSetupStatus>['data']>
}): React.JSX.Element {
  const { t } = useTranslation()
  const next = status.next_step
  const nextText = usePageText(variant, next ?? 'tracking')

  if (next && !status.ready)
    return (
      <Card className="border-primary/40 bg-primary/5">
        <CardContent className="flex flex-wrap items-center gap-4">
          <div className="min-w-0 flex-1">
            <div className="text-xs font-medium uppercase tracking-wide text-primary">
              {t('overview.nextStep')}
            </div>
            <div className="mt-1 text-lg font-semibold">{nextText.title}</div>
            <p className="text-sm text-muted-foreground">{nextText.description}</p>
          </div>
          <Button asChild>
            <Link to={`/${variant}/${next}`}>
              {t('overview.open', { page: nextText.title })}
              <ArrowRight />
            </Link>
          </Button>
        </CardContent>
      </Card>
    )

  return (
    <Card className="border-success/40 bg-success/5">
      <CardContent className="flex flex-wrap items-center gap-4">
        <CheckCircle2 className="size-8 shrink-0 text-success" />
        <div className="min-w-0 flex-1">
          <div className="text-lg font-semibold">{t('overview.ready')}</div>
          <p className="text-sm text-muted-foreground">
            {next ? t('overview.readyButOpen', { page: nextText.title }) : t('overview.readyAll')}
          </p>
        </div>
        {next && (
          <Button asChild variant="outline">
            <Link to={`/${variant}/${next}`}>{nextText.title}</Link>
          </Button>
        )}
        <Button asChild>
          <Link to={`/${variant}/tracking`}>
            <Play />
            {t('overview.toTracking')}
          </Link>
        </Button>
      </CardContent>
    </Card>
  )
}

function StepRow({
  variant,
  step,
  index,
  next
}: {
  variant: Variant
  step: SetupStep
  index: number
  next: boolean
}): React.JSX.Element {
  const { t } = useTranslation()
  const text = usePageText(variant, step.id)
  const confirm = useConfirmStep(variant)
  const detail = stepDetail(step, t)

  return (
    <div
      className={cn(
        'flex items-center gap-3 rounded-md px-2 py-2.5',
        next && 'bg-primary/5 ring-1 ring-primary/30'
      )}
    >
      <span
        className={cn(
          'flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold',
          step.done
            ? 'bg-success/20 text-success'
            : next
              ? 'bg-primary text-primary-foreground'
              : 'bg-muted text-muted-foreground'
        )}
      >
        {step.done ? <Check className="size-4" /> : index}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{text.title}</span>
          {step.optional && (
            <Badge variant="outline" className="text-[10px]">
              {t('overview.optional')}
            </Badge>
          )}
        </div>
        {detail && (
          <p className={cn('text-xs', detail.warn ? 'text-warning' : 'text-muted-foreground')}>
            {detail.warn && <AlertTriangle className="mr-1 inline size-3" />}
            {detail.text}
          </p>
        )}
        {step.parts.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {step.parts.map((p) => (
              <span
                key={p.id}
                className={cn(
                  'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]',
                  p.done ? 'border-success/40 text-success' : 'text-muted-foreground'
                )}
              >
                {p.done ? <Check className="size-3" /> : <Circle className="size-2.5" />}
                {t(`overview.parts.${p.id}`)}
                {p.optional && !p.done && ` (${t('overview.optional')})`}
              </span>
            ))}
          </div>
        )}
      </div>
      {step.confirmable && !step.done && (
        <Button
          size="sm"
          variant="ghost"
          onClick={() => confirm.mutate(step.id, { onError: (err) => toast.error(err.message) })}
          title={t('overview.markDoneHint')}
        >
          <Check />
          {t('overview.markDone')}
        </Button>
      )}
      <Button asChild size="sm" variant={next ? 'default' : 'outline'}>
        <Link to={`/${variant}/${step.id}`}>
          {t('overview.go')}
          <ArrowRight />
        </Link>
      </Button>
    </div>
  )
}

function stepDetail(
  step: SetupStep,
  t: (key: string, opts?: Record<string, unknown>) => string
): { text: string; warn?: boolean } | null {
  const d = step.detail as Record<string, unknown>
  if (step.id === 'cameras') {
    const names = d.names as Record<string, string>
    const missing = step.parts.filter((p) => !p.done).map((p) => p.id.replace('camera_', ''))
    if (missing.length)
      return {
        warn: true,
        text: t('overview.detail.notConnected', {
          cameras: missing
            .map((r) => (r === '0' ? names[r] : `${r.toUpperCase()} (${names[r]})`))
            .join(', ')
        })
      }
    return {
      text: Object.entries(names)
        .map(([r, n]) => (r === '0' ? n : `${r.toUpperCase()}: ${n}`))
        .join(' · ')
    }
  }
  if (step.id === 'calibration' && d.other_cameras)
    return { warn: true, text: t('overview.detail.otherCameras') }
  if (d.blocks_tracking) return { warn: true, text: t('overview.detail.needsTarget') }
  if (!step.done) return { text: t(`overview.detail.todo.${step.id}`, { defaultValue: '' }) || '' }
  return null
}
