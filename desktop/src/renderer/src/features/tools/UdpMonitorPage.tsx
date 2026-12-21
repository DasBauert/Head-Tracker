import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Info, Loader2, Play, Square } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { StatTile } from '@renderer/components/stats/StatTile'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Input } from '@renderer/components/ui/input'
import { Label } from '@renderer/components/ui/label'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { useApi, unwrap, type Schemas } from '@renderer/lib/api'
import { useServerEvent } from '@renderer/lib/events'
import { useSettings } from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

type UdpStatus = Schemas['UdpStatus']
interface Sample {
  t: number
  v: [number, number, number]
}

const HISTORY_S = 10
const AXES = [
  { label: 'X', color: '#ef4444' },
  { label: 'Y', color: '#22c55e' },
  { label: 'Z', color: '#3b82f6' }
]
const fmt = (v: number | null | undefined, digits = 1): string =>
  v === null || v === undefined ? '–' : v.toFixed(digits)

/**
 * Listens on the UDP port itself and shows what would arrive at the receiver:
 * decoded packets (<6d), rate, latency and history. Leaving the page releases
 * the port again.
 */
export function UdpMonitorPage({ variant }: { variant: Variant }): React.JSX.Element {
  const { t } = useTranslation()
  const api = useApi()
  const settings = useSettings(variant).data
  const [ip, setIp] = useState<string | null>(null)
  const [port, setPort] = useState<string | null>(null)
  const [status, setStatus] = useState<UdpStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [samples, setSamples] = useState<Sample[]>([])
  const [now, setNow] = useState(0)
  const history = useRef<Sample[]>([])
  const pending = useRef<UdpStatus | null>(null)
  const frame = useRef<number | null>(null)

  const ipValue = ip ?? settings?.udp_ip ?? '127.0.0.1'
  const portValue = port ?? String(settings?.udp_port ?? 4242)

  useEffect(() => {
    void api.GET('/api/udp-monitor').then((r) => r.data && setStatus(r.data))
    return () => {
      void api.DELETE('/api/udp-monitor')
      if (frame.current !== null) cancelAnimationFrame(frame.current)
    }
  }, [api])

  // clock for "no packets for > 1 s" (events keep coming without packets too)
  useEffect(() => {
    const tick = (): void => setNow(Date.now() / 1000)
    tick()
    const id = setInterval(tick, 500)
    return () => clearInterval(id)
  }, [])

  useServerEvent('udp', (event) => {
    const s = event as unknown as UdpStatus
    const last = s.last
    const h = history.current
    if (last && (!h.length || h[h.length - 1].t !== last.received)) {
      h.push({ t: last.received, v: [last.x, last.y, last.z] })
      while (h.length && h[0].t < last.received - HISTORY_S) h.shift()
    }
    pending.current = s
    if (frame.current === null)
      frame.current = requestAnimationFrame(() => {
        frame.current = null
        setStatus(pending.current)
        setSamples([...history.current])
      })
  })

  const start = async (): Promise<void> => {
    setBusy(true)
    history.current = []
    setSamples([])
    try {
      setStatus(
        unwrap(
          await api.POST('/api/udp-monitor', { body: { ip: ipValue, port: Number(portValue) } })
        )
      )
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const stop = async (): Promise<void> => {
    setStatus(unwrap(await api.DELETE('/api/udp-monitor')))
  }

  const running = status?.running ?? false
  const last = status?.last
  const stale = last ? now - last.received > 1 : true

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-5 p-6">
      <PageHeader title={t('pages.udp-monitor.title')} description={t('udp.description')} />

      <Card>
        <CardContent className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="udp-ip">{t('udp.ip')}</Label>
            <Input
              id="udp-ip"
              value={ipValue}
              onChange={(e) => setIp(e.target.value)}
              disabled={running}
              className="w-40 font-mono"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="udp-port">{t('udp.port')}</Label>
            <Input
              id="udp-port"
              type="number"
              min={1}
              max={65535}
              value={portValue}
              onChange={(e) => setPort(e.target.value)}
              disabled={running}
              className="w-28 font-mono"
            />
          </div>
          {running ? (
            <Button variant="outline" onClick={() => void stop()}>
              <Square />
              {t('udp.stop')}
            </Button>
          ) : (
            <Button onClick={() => void start()} disabled={busy}>
              {busy ? <Loader2 className="animate-spin" /> : <Play />}
              {t('udp.start')}
            </Button>
          )}
          <span className="flex items-center gap-2 text-sm text-muted-foreground">
            <span
              className={
                running
                  ? stale
                    ? 'size-2 rounded-full bg-warning'
                    : 'size-2 animate-pulse rounded-full bg-success'
                  : 'size-2 rounded-full bg-muted-foreground/40'
              }
            />
            {running
              ? stale
                ? t('udp.waiting', { addr: `${status?.ip}:${status?.port}` })
                : t('udp.receiving')
              : t('udp.stopped')}
          </span>
        </CardContent>
      </Card>

      <Notice tone="info" icon={Info}>
        {t('udp.portHint')}
      </Notice>
      {status?.error && (
        <Notice tone="warn" icon={AlertTriangle}>
          {status.error}
        </Notice>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {AXES.map((a, i) => (
          <StatTile
            key={a.label}
            label={a.label}
            value={fmt(last ? [last.x, last.y, last.z][i] : null)}
            unit="cm"
            tone={last && !stale ? 'default' : 'muted'}
          />
        ))}
        <StatTile
          label={t('udp.rate')}
          value={fmt(status?.rate_hz, 0)}
          unit="Hz"
          tone={running ? (status?.rate_hz ? 'good' : 'warn') : 'muted'}
        />
        <StatTile
          label={t('udp.latency')}
          value={fmt(last?.latency_ms, 1)}
          unit="ms"
          hint={t('udp.latencyHint')}
        />
        <StatTile label={t('udp.packets')} value={status?.count ?? 0} />
        <StatTile
          label={t('udp.invalid')}
          value={status?.invalid ?? 0}
          tone={status?.invalid ? 'bad' : 'muted'}
          hint={t('udp.invalidHint')}
        />
        <StatTile label={t('udp.source')} value={last?.source ?? '–'} tone="muted" />
      </div>

      <Card className="gap-3">
        <CardHeader>
          <CardTitle className="text-sm">{t('udp.history', { s: HISTORY_S })}</CardTitle>
        </CardHeader>
        <CardContent>
          <History samples={samples} now={last?.received ?? 0} />
        </CardContent>
      </Card>
    </div>
  )
}

/** X/Y/Z of the last seconds, each axis around its own mean, shared scale. */
function History({ samples, now }: { samples: Sample[]; now: number }): React.JSX.Element {
  const W = 1000
  const H = 160
  if (samples.length < 2)
    return (
      <div className="flex h-40 items-center justify-center text-sm text-muted-foreground">–</div>
    )
  const means = [0, 1, 2].map((k) => samples.reduce((s, p) => s + p.v[k], 0) / samples.length)
  const span = Math.max(2, ...samples.flatMap((p) => p.v.map((v, k) => Math.abs(v - means[k]))))
  const x = (t: number): number => W - ((now - t) / HISTORY_S) * W
  const y = (v: number, k: number): number => H / 2 - ((v - means[k]) / span) * (H / 2 - 4)
  return (
    <div className="flex flex-col gap-1">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-40 w-full">
        <line
          x1={0}
          x2={W}
          y1={H / 2}
          y2={H / 2}
          className="stroke-border"
          vectorEffect="non-scaling-stroke"
        />
        {AXES.map((a, k) => (
          <path
            key={a.label}
            d={samples
              .map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.v[k], k).toFixed(1)}`)
              .join('')}
            fill="none"
            stroke={a.color}
            strokeWidth={1.5}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </svg>
      <p className="text-right font-mono text-[11px] text-muted-foreground">
        ±{span.toFixed(1)} cm
      </p>
    </div>
  )
}
