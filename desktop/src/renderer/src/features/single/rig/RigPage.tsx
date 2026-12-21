import { useState } from 'react'
import { AlertTriangle, Info, Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Notice } from '@renderer/components/ui-extra/Notice'
import { useLiveSetting } from '@renderer/lib/useLiveSetting'
import { AxisView } from '@renderer/components/scene/AxisView'
import { VIEWS, type AxisPoint, type Vec3 } from '@renderer/components/scene/axisViews'
import { PositionsTable } from '@renderer/components/scene/PositionsTable'
import { RigPreview } from '@renderer/components/scene/RigPreview'
import { LED_COLORS, TRACKED_COLOR } from './rigConstants'

export interface Rig {
  leds: [Vec3, Vec3, Vec3]
  tracked_point: Vec3
}

const PRESETS: { id: string; rig: Rig }[] = [
  {
    id: 'classic',
    rig: {
      leds: [
        [-13.5, 0, 0],
        [13.5, 0, 0],
        [0, 15, 0]
      ],
      tracked_point: [0, 0, 0]
    }
  },
  {
    id: 'forward',
    rig: {
      leds: [
        [-13.5, 0, 0],
        [13.5, 0, 0],
        [0, 12, 8]
      ],
      tracked_point: [0, 0, 0]
    }
  },
  {
    id: 'cap',
    rig: {
      leds: [
        [-7, 8, 2],
        [7, 8, 2],
        [0, 11, 10]
      ],
      tracked_point: [0, 0, 6]
    }
  }
]

const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0]
]
const norm = (a: Vec3): number => Math.hypot(...a)

/**
 * Rig geometry of the IR variant: place three LEDs freely (drag or type) and
 * define the tracked point whose position is sent. Saves immediately - running
 * tracking/calibration picks it up live.
 */
export function RigPage(): React.JSX.Element {
  const { t } = useTranslation()
  const [server, save] = useLiveSetting('single', 'rig', 250)
  const [selected, setSelected] = useState<number | null>(null)
  if (!server)
    return (
      <div className="p-6">
        <Loader2 className="size-5 animate-spin text-muted-foreground" />
      </div>
    )
  const rig = server as unknown as Rig
  const leds = rig.leds
  const set = (index: number, p: Vec3): void => {
    const next: Rig = { leds: [...leds] as Rig['leds'], tracked_point: rig.tracked_point }
    if (index === 3) next.tracked_point = p
    else next.leds[index] = p
    save(next as never)
  }

  // area of the triangle and orientation of its plane (normal ~ Z = facing the camera)
  const normal = cross(sub(leds[1], leds[0]), sub(leds[2], leds[0]))
  const area = norm(normal) / 2
  const facing = area > 0 ? Math.abs(normal[2]) / norm(normal) : 0
  const flat = area >= 5 && facing > 0.97
  const points: AxisPoint[] = [
    ...leds.map((at, i) => ({ at, color: LED_COLORS[i], label: String(i + 1) })),
    { at: rig.tracked_point, color: TRACKED_COLOR, cross: true }
  ]

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader title={t('pages.rig.title')} description={t('rig.description')} />
      <Notice tone="info" icon={Info}>
        {t('rig.coordinates')}
      </Notice>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {VIEWS.map((v) => (
          <AxisView
            key={v.id}
            view={v}
            points={points}
            selected={selected}
            onSelect={setSelected}
            onMove={set}
          />
        ))}
      </div>

      {/* hints below the views: showing/hiding them does not shift anything while dragging */}
      {area < 5 && (
        <Notice tone="bad" icon={AlertTriangle}>
          {t('rig.collinear')}
        </Notice>
      )}
      {flat && (
        <Notice tone="warn" icon={AlertTriangle}>
          {t('rig.flatHint')}
        </Notice>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-sm">{t('rig.positions')}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            <PositionsTable
              rows={points.map((p, i) => ({
                ...p,
                name: i === 3 ? t('rig.trackedPoint') : t('rig.led', { n: i + 1 })
              }))}
              selected={selected}
              onSelect={setSelected}
              onChange={set}
            />
            <p className="pt-1 text-xs text-muted-foreground">{t('rig.trackedHint')}</p>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-4">
          <Card className="gap-3">
            <CardHeader>
              <CardTitle className="text-sm">{t('rig.presets')}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              {PRESETS.map((p) => (
                <Button key={p.id} variant="outline" size="sm" onClick={() => save(p.rig as never)}>
                  {t(`rig.preset.${p.id}`)}
                </Button>
              ))}
            </CardContent>
          </Card>
          <Card className="gap-0 overflow-hidden py-0">
            <div className="h-64">
              <RigPreview rig={rig} />
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
