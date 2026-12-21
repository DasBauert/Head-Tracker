import { Info } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'

import { Button } from '@renderer/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger
} from '@renderer/components/ui/dialog'
import { useApi, unwrap } from '@renderer/lib/api'
import { useBackend } from '@renderer/lib/backend'

/**
 * MJPEG image that ends its stream when it goes away. A removed img keeps its
 * connection open until garbage collection, and the browser allows only 6 per
 * server: after a few opened demos all further requests would hang.
 */
function DemoStream({ src, alt }: { src: string; alt: string }): React.JSX.Element {
  const ref = useRef<HTMLImageElement>(null)
  // src only here: StrictMode runs the cleanup once right after mounting
  useEffect(() => {
    const img = ref.current
    if (!img) return
    img.src = src
    return () => {
      img.src = ''
    }
  }, [src])
  return (
    <img ref={ref} alt={alt} className="aspect-[4/3] w-full object-contain" draggable={false} />
  )
}

/**
 * i button next to the page title: dialog with an animated demo (fake scene
 * from the backend, MJPEG) and the steps of what to do on the page.
 * Texts: help.<id>.{title, steps[], tip}; id = "<variant>-<page>".
 * The demo only runs while the dialog is open (the img is removed).
 * labeled: a visible button with text instead of the small i.
 */
export function HelpButton({
  id,
  labeled = false
}: {
  id: string
  labeled?: boolean
}): React.JSX.Element | null {
  const { t, i18n } = useTranslation()
  const api = useApi()
  const { url } = useBackend()
  const [open, setOpen] = useState(false)
  const demos = useQuery({
    queryKey: ['demos'],
    staleTime: Infinity,
    queryFn: async () => unwrap(await api.GET('/api/demo'))
  })
  if (!i18n.exists(`help.${id}.steps`)) return null
  const steps = t(`help.${id}.steps`, { returnObjects: true }) as string[]
  const tip = i18n.exists(`help.${id}.tip`) ? t(`help.${id}.tip`) : null
  const hasDemo = demos.data?.includes(id) ?? false

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {labeled ? (
          <Button variant="outline" className="shrink-0">
            <Info />
            {t('help.show')}
          </Button>
        ) : (
          <Button
            variant="ghost"
            size="icon"
            className="size-7 text-muted-foreground hover:text-primary"
            aria-label={t('help.open')}
            title={t('help.open')}
          >
            <Info className="size-4.5" />
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className={hasDemo ? 'sm:max-w-4xl' : 'sm:max-w-lg'}>
        <DialogHeader>
          <DialogTitle>{t(`help.${id}.title`)}</DialogTitle>
          <DialogDescription>{t('help.subtitle')}</DialogDescription>
        </DialogHeader>
        <div className={hasDemo ? 'grid grid-cols-1 gap-5 md:grid-cols-[1fr_18rem]' : ''}>
          {hasDemo && open && url && (
            <div className="self-start overflow-hidden rounded-lg border bg-black">
              <DemoStream src={`${url}/api/demo/${id}`} alt={t(`help.${id}.title`)} />
            </div>
          )}
          <div className="flex flex-col gap-3">
            <ol className="flex flex-col gap-2.5">
              {steps.map((step, i) => (
                <li key={i} className="flex gap-2.5 text-sm">
                  <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/15 text-xs font-semibold text-primary">
                    {i + 1}
                  </span>
                  <span className="text-muted-foreground">{step}</span>
                </li>
              ))}
            </ol>
            {tip && (
              <p className="rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-xs text-muted-foreground">
                {tip}
              </p>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
