import { useState } from 'react'
import { AlertTriangle, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { AxisView } from '@renderer/components/scene/AxisView'
import { HEAD_VIEWS, type Vec3 } from '@renderer/components/scene/axisViews'
import { HEAD_COLORS } from '@renderer/components/scene/headColors'
import { HeadPreview } from '@renderer/components/scene/HeadPreview'
import { PositionsTable } from '@renderer/components/scene/PositionsTable'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Notice } from '@renderer/components/ui-extra/Notice'

const ORIGIN: Vec3 = [0, 0, 0]
const VIEW_RANGE_CM = 25

/**
 * Marker A (fixed at the origin), marker B and the tracked point in head
 * coordinates: three axis views, positions, presets and a 3D view.
 */
export function HeadGeometryEditor({
  markerB,
  tracked,
  status,
  onChangeB,
  onChangeTracked
}: {
  /** null = not used with the current settings */
  markerB: Vec3 | null
  tracked: Vec3 | null
  status: string
  /** without them everything is read-only (measurement running) */
  onChangeB?: (point: Vec3) => void
  onChangeTracked?: (point: Vec3) => void
}): React.JSX.Element {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<number | null>(null)

  const entries = [
    { name: t('head.legendA'), color: HEAD_COLORS.markerA, at: ORIGIN, label: 'A', fixed: true },
    ...(markerB
      ? [
          {
            name: t('head.legendB'),
            color: HEAD_COLORS.markerB,
            at: markerB,
            label: 'B',
            onChange: onChangeB
          }
        ]
      : []),
    ...(tracked
      ? [
          {
            name: t('head.legendTracked'),
            color: HEAD_COLORS.tracked,
            at: tracked,
            cross: true,
            onChange: onChangeTracked
          }
        ]
      : [])
  ] as {
    name: string
    color: string
    at: Vec3
    label?: string
    fixed?: boolean
    cross?: boolean
    onChange?: (point: Vec3) => void
  }[]
  const outside = entries.some((e) => e.at.some((v) => Math.abs(v) > VIEW_RANGE_CM))
  const editable = Boolean(onChangeB && onChangeTracked)
  const move = editable ? (i: number, p: Vec3): void => entries[i].onChange?.(p) : undefined

  return (
    <div className="flex flex-col gap-5">
      <Notice tone="info" icon={Info}>
        {t('head.coordinates')}
      </Notice>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {HEAD_VIEWS.map((v) => (
          <AxisView
            key={v.id}
            view={v}
            points={entries}
            selected={selected}
            onSelect={setSelected}
            onMove={move}
          />
        ))}
      </div>

      {outside && (
        <Notice tone="warn" icon={AlertTriangle}>
          {t('head.outsideViews', { cm: VIEW_RANGE_CM })}
        </Notice>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1fr_24rem]">
        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-sm">{t('rig.positions')}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            <PositionsTable
              rows={entries}
              selected={selected}
              onSelect={setSelected}
              onChange={move}
            />
            <p className="pt-1 text-xs text-muted-foreground">{status}</p>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-4">
          <Card className="gap-3">
            <CardHeader>
              <CardTitle className="text-sm">{t('rig.presets')}</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">{t('head.noPresets')}</p>
            </CardContent>
          </Card>
          <Card className="gap-0 overflow-hidden py-0">
            <div className="h-64">
              <HeadPreview markerB={markerB} tracked={tracked} />
            </div>
            <p className="border-t px-3 py-2 text-xs text-muted-foreground">
              {t('head.previewHint')}
            </p>
          </Card>
        </div>
      </div>
    </div>
  )
}
