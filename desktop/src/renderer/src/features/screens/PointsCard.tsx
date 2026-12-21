import { Plus, Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Input } from '@renderer/components/ui/input'
import type { ScreenLayout } from '@renderer/lib/queries'
import { cn } from '@renderer/lib/utils'
import { Vec3Fields } from './fields'
import { pointLabel, type Vec3 } from './layout'

type Point = ScreenLayout['points'][number]

/** The measured points (see CapturePanel) - editable, or typed in. Screens assign them to corners. */
export function PointsCard({
  points,
  usedBy,
  onAdd,
  onChange,
  highlight,
  onHighlight,
  className
}: {
  points: Point[]
  /** point id -> names of the screens using it */
  usedBy: Record<string, string[]>
  /** add a point (typed in), returns its id */
  onAdd: (position: Vec3) => string
  onChange: (points: Point[]) => void
  highlight: string | null
  onHighlight: (id: string | null) => void
  className?: string
}): React.JSX.Element {
  const { t } = useTranslation()
  const remove = (id: string): void => {
    onChange(points.filter((p) => p.id !== id))
    if (highlight === id) onHighlight(null)
  }

  return (
    <Card className={cn('gap-0 py-0', className)}>
      <CardHeader className="border-b py-3 [.border-b]:pb-3">
        <CardTitle className="text-sm">{t('screens.points')}</CardTitle>
      </CardHeader>
      <CardContent className="flex min-h-0 flex-1 flex-col gap-3 py-4">
        {points.length === 0 && (
          <p className="text-xs text-muted-foreground">{t('screens.noPoints')}</p>
        )}
        {/* long lists scroll inside the card, the page stays short */}
        <div className="-mr-2 flex max-h-[28rem] min-h-0 flex-col gap-2 overflow-y-auto pr-2 xl:max-h-none xl:flex-1">
          {points.map((p, i) => (
            <div
              key={p.id}
              onMouseEnter={() => onHighlight(p.id)}
              onMouseLeave={() => onHighlight(null)}
              className={`flex flex-col gap-2 rounded-md border p-2.5 ${
                highlight === p.id ? 'border-primary/60 bg-primary/5' : 'bg-background/50'
              }`}
            >
              <div className="flex items-center gap-2">
                <span className="w-7 font-mono text-xs font-semibold text-orange-400">
                  {pointLabel(i)}
                </span>
                <Input
                  value={p.name}
                  placeholder={t('screens.pointName')}
                  className="h-7 flex-1 text-xs"
                  onChange={(e) =>
                    onChange(
                      points.map((q) => (q.id === p.id ? { ...q, name: e.target.value } : q))
                    )
                  }
                />
                <Button
                  size="icon"
                  variant="ghost"
                  className="size-7"
                  title={
                    usedBy[p.id]?.length
                      ? t('screens.deletePointUsed', { screens: usedBy[p.id].join(', ') })
                      : t('screens.deletePoint')
                  }
                  onClick={() => remove(p.id)}
                >
                  <Trash2 />
                </Button>
              </div>
              <Vec3Fields
                value={p.position_cm as Vec3}
                labels={['X cm', 'Y cm', 'Z cm']}
                onChange={(v) =>
                  onChange(points.map((q) => (q.id === p.id ? { ...q, position_cm: v } : q)))
                }
              />
              {usedBy[p.id]?.length ? (
                <span className="text-[11px] text-muted-foreground">
                  {t('screens.usedBy', { screens: usedBy[p.id].join(', ') })}
                </span>
              ) : null}
            </div>
          ))}
        </div>
        <Button size="sm" variant="outline" onClick={() => onAdd([0, 0, 100])}>
          <Plus />
          {t('screens.addPoint')}
        </Button>
      </CardContent>
    </Card>
  )
}
