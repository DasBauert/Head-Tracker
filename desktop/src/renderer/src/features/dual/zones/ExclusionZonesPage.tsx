import { useRef, useState } from 'react'
import { Eraser, Loader2, MousePointer2, Undo2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { CameraView, type ImagePoint } from '@renderer/components/camera/CameraView'
import { PageHeader } from '@renderer/components/layout/PageHeader'
import { Segmented } from '@renderer/components/ui-extra/Segmented'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import type { Schemas } from '@renderer/lib/api'
import { useDetections } from '@renderer/lib/useDetections'
import { useLiveSetting } from '@renderer/lib/useLiveSetting'
import { usePreview } from '@renderer/lib/usePreview'
import { makeRect, scaleRects, zoneAt, type Rect, type Size } from '@renderer/lib/zones'

type View = 'raw' | 'masks'
type Role = 'a' | 'b'

/**
 * Setup step 4: mask out image areas that wrongly look like a marker (plant,
 * lamp, poster). Drag a rectangle = zone, right-click = delete zone. Saves
 * immediately.
 */
export function ExclusionZonesPage(): React.JSX.Element {
  const { t } = useTranslation()
  const preview = usePreview('dual')
  const [view, setView] = useState<View>('raw')
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-5 p-6">
      <PageHeader
        title={t('pages.exclusion-zones.title')}
        description={t('zones.description')}
        actions={
          <Segmented
            value={view}
            onChange={setView}
            options={[
              { value: 'raw', label: t('zones.viewRaw') },
              { value: 'masks', label: t('zones.viewMasks') }
            ]}
          />
        }
      />
      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        <MousePointer2 className="size-4 text-primary" />
        {t('zones.hint')}
      </p>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        {(['a', 'b'] as const).map((role) => (
          <ZoneEditor key={role} role={role} view={view} session={preview.session} />
        ))}
      </div>
    </div>
  )
}

function ZoneEditor({
  role,
  view,
  session
}: {
  role: Role
  view: View
  session: Schemas['SessionStatus'] | null
}): React.JSX.Element {
  const { t } = useTranslation()
  const [zones, setZones] = useLiveSetting('dual', `exclude_zones_${role}` as 'exclude_zones_a', 50)
  const detections = useDetections()
  // start point in a ref (events can arrive faster than re-rendering happens),
  // state only for showing the rectangle while dragging
  const dragStart = useRef<ImagePoint | null>(null)
  const [drag, setDrag] = useState<{ start: ImagePoint; end: ImagePoint } | null>(null)
  const [hover, setHover] = useState(-1)
  const [history, setHistory] = useState<Schemas['ZoneSet'][]>([])

  const mode = session?.modes[role]
  const size: Size | null = mode ? [mode.width, mode.height] : null
  // display and editing always in the current camera resolution
  const rects: Rect[] =
    zones && size ? scaleRects(zones.rects as Rect[], zones.size as Size | null, size) : []

  const commit = (next: Rect[]): void => {
    if (!zones || !size) return
    setHistory([...history.slice(-20), zones])
    setZones({ size, rects: next })
  }

  const blobs = detections?.[role]
  const stroke = size ? Math.max(size[0], size[1]) / 320 : 1

  return (
    <Card className="gap-0 overflow-hidden py-0">
      <CardHeader className="flex flex-row items-center gap-2 border-b py-3 [.border-b]:pb-3">
        <CardTitle className="flex-1 text-sm">
          {t('tracking.camera', { role: role.toUpperCase() })}
          <span className="ml-2 font-normal text-muted-foreground">
            {t('settings.zones', { count: rects.length })}
          </span>
        </CardTitle>
        <Button
          size="sm"
          variant="ghost"
          disabled={history.length === 0}
          onClick={() => {
            const prev = history[history.length - 1]
            setHistory(history.slice(0, -1))
            setZones(prev)
          }}
        >
          <Undo2 />
          {t('zones.undo')}
        </Button>
        <Button size="sm" variant="ghost" disabled={rects.length === 0} onClick={() => commit([])}>
          <Eraser />
          {t('zones.clear')}
        </Button>
      </CardHeader>
      <CardContent className="bg-black p-0">
        {mode && session && size ? (
          <CameraView
            role={role}
            width={mode.width}
            height={mode.height}
            sessionKey={session.started_at}
            view={view}
            className="rounded-none border-0"
            cursor={hover >= 0 ? 'pointer' : 'crosshair'}
            onImagePointerDown={(p) => {
              dragStart.current = p
              setDrag({ start: p, end: p })
            }}
            onImagePointerMove={(p) => {
              const start = dragStart.current
              if (start) setDrag({ start, end: p })
              else setHover(zoneAt(rects, p.x, p.y))
            }}
            onImagePointerUp={(p) => {
              const start = dragStart.current
              dragStart.current = null
              setDrag(null)
              if (!start) return
              const rect = makeRect(start, p, size)
              if (rect) commit([...rects, rect])
            }}
            onImageContextMenu={(p) => {
              const i = zoneAt(rects, p.x, p.y)
              if (i >= 0) commit(rects.filter((_, j) => j !== i))
            }}
          >
            {rects.map(([x1, y1, x2, y2], i) => (
              <rect
                key={i}
                x={Math.min(x1, x2)}
                y={Math.min(y1, y2)}
                width={Math.abs(x2 - x1)}
                height={Math.abs(y2 - y1)}
                fill={i === hover ? '#ef4444' : '#9ca3af'}
                fillOpacity={i === hover ? 0.3 : 0.25}
                stroke={i === hover ? '#ef4444' : '#e5e7eb'}
                strokeWidth={stroke}
                strokeDasharray={`${stroke * 4} ${stroke * 3}`}
              />
            ))}
            {drag && (
              <rect
                x={Math.min(drag.start.x, drag.end.x)}
                y={Math.min(drag.start.y, drag.end.y)}
                width={Math.abs(drag.end.x - drag.start.x)}
                height={Math.abs(drag.end.y - drag.start.y)}
                fill="#22d3ee"
                fillOpacity={0.2}
                stroke="#22d3ee"
                strokeWidth={stroke}
              />
            )}
            {/* where the markers are detected despite the zones */}
            {blobs?.a && (
              <circle
                cx={blobs.a[0]}
                cy={blobs.a[1]}
                r={stroke * 6}
                fill="none"
                stroke="#ef4444"
                strokeWidth={stroke * 2}
              />
            )}
            {blobs?.b && (
              <circle
                cx={blobs.b[0]}
                cy={blobs.b[1]}
                r={stroke * 5}
                fill="none"
                stroke="#3b82f6"
                strokeWidth={stroke * 2}
              />
            )}
          </CameraView>
        ) : (
          <div className="flex aspect-[4/3] items-center justify-center">
            <Loader2 className="size-5 animate-spin text-muted-foreground" />
          </div>
        )}
      </CardContent>
    </Card>
  )
}
