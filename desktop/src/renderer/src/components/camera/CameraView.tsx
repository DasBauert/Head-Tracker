import { useState } from 'react'
import { CameraOff } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { useBackend } from '@renderer/lib/backend'
import { cn } from '@renderer/lib/utils'

export type StreamView = 'raw' | 'mask_a' | 'mask_b' | 'masks' | 'mask'

/** Magnification while the mouse button is held on an image with onImagePick. */
const PICK_ZOOM = 4

export interface ImagePoint {
  x: number
  y: number
}

/** Pointer event converted to image pixels (independent of the display size). */
export type ImagePointerHandler = (
  point: ImagePoint,
  event: React.PointerEvent | React.MouseEvent
) => void

/**
 * Live camera image of the running session (MJPEG) with an SVG overlay. Children
 * are SVG elements in IMAGE pixels (viewBox = image size) - overlays and
 * clicks/rectangles therefore need no conversion to the display size.
 */
export function CameraView({
  role,
  width,
  height,
  sessionKey,
  view = 'raw',
  label,
  badge,
  fps = 30,
  className,
  maxHeight,
  cursor,
  src: srcOverride,
  onImagePointerDown,
  onImagePointerMove,
  onImagePointerUp,
  onImageContextMenu,
  onImagePick,
  children
}: {
  role: string
  width: number
  height: number
  /** Changes on every session (re)start -> the stream reconnects */
  sessionKey: string | number
  view?: StreamView
  label?: string
  badge?: React.ReactNode
  fps?: number
  className?: string
  /**
   * At most this tall (CSS length, e.g. "40vh"): the width is limited to match
   * the aspect ratio - without black bars and also in centred grids (where the
   * frame would otherwise have no width)
   */
  maxHeight?: string
  /** CSS cursor over the image as soon as pointer handlers are set */
  cursor?: string
  /** A fixed image instead of the live stream (e.g. a still image of a capture) */
  src?: string
  onImagePointerDown?: ImagePointerHandler
  onImagePointerMove?: ImagePointerHandler
  onImagePointerUp?: ImagePointerHandler
  onImageContextMenu?: ImagePointerHandler
  /**
   * Pick a point precisely: pressing zooms in around the pointer, moving fine-tunes
   * (the image moves more slowly than the pointer), releasing picks the point.
   */
  onImagePick?: ImagePointerHandler
  children?: React.ReactNode
}): React.JSX.Element {
  const { t } = useTranslation()
  const { url } = useBackend()
  // the error state only applies to exactly this stream URL (new session -> new attempt)
  const [brokenSrc, setBrokenSrc] = useState<string | null>(null)
  const [zoom, setZoom] = useState<{ origin: ImagePoint; at: ImagePoint } | null>(null)
  const interactive = Boolean(
    onImagePointerDown ||
    onImagePointerMove ||
    onImagePointerUp ||
    onImageContextMenu ||
    onImagePick
  )

  // screen -> image pixels via the SVG transformation (accounts for scaling
  // and letterboxing through preserveAspectRatio)
  const toImage = (e: React.PointerEvent | React.MouseEvent): ImagePoint | null => {
    const ctm = (e.currentTarget as SVGSVGElement).getScreenCTM()
    if (!ctm) return null
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse())
    return {
      x: Math.min(Math.max(p.x, 0), width - 1),
      y: Math.min(Math.max(p.y, 0), height - 1)
    }
  }
  const handle =
    (fn?: ImagePointerHandler) =>
    (e: React.PointerEvent | React.MouseEvent): void => {
      if (!fn) return
      const p = toImage(e)
      if (p) fn(p, e)
    }
  const src = srcOverride ?? `${url}/api/stream/${role}?view=${view}&fps=${fps}&k=${sessionKey}`
  const broken = brokenSrc === src

  return (
    <div
      className={cn(
        'relative overflow-hidden rounded-lg border bg-black',
        maxHeight && 'mx-auto',
        className
      )}
      style={{
        aspectRatio: `${width} / ${height}`,
        width: maxHeight ? `min(100%, calc(${maxHeight} * ${width / height}))` : undefined
      }}
    >
      <div
        className="absolute inset-0"
        style={
          zoom
            ? {
                transform: `scale(${PICK_ZOOM})`,
                transformOrigin: `${(zoom.origin.x / width) * 100}% ${(zoom.origin.y / height) * 100}%`
              }
            : undefined
        }
      >
        {!broken ? (
          <img
            key={src}
            src={src}
            alt={label}
            draggable={false}
            onError={() => setBrokenSrc(src)}
            className="absolute inset-0 size-full object-contain"
          />
        ) : (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-muted-foreground">
            <CameraOff className="size-6" />
            <span className="text-xs">{t('cameraView.noStream')}</span>
          </div>
        )}
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="xMidYMid meet"
          className={cn('absolute inset-0 size-full', !interactive && 'pointer-events-none')}
          style={
            interactive
              ? { cursor: zoom ? 'none' : (cursor ?? 'crosshair'), touchAction: 'none' }
              : undefined
          }
          onPointerDown={
            onImagePointerDown || onImagePick
              ? (e) => {
                  if (e.button !== 0) return
                  try {
                    // keep tracking a drag beyond the image edge
                    ;(e.currentTarget as SVGSVGElement).setPointerCapture(e.pointerId)
                  } catch {
                    // no active pointer (e.g. synthetic event) - dragging works anyway
                  }
                  handle(onImagePointerDown)(e)
                  const p = onImagePick && toImage(e)
                  if (p) setZoom({ origin: p, at: p })
                }
              : undefined
          }
          onPointerMove={
            onImagePointerMove || zoom
              ? (e) => {
                  handle(onImagePointerMove)(e)
                  const p = zoom && toImage(e)
                  if (p) setZoom((z) => z && { ...z, at: p })
                }
              : undefined
          }
          onPointerUp={
            onImagePointerUp || zoom
              ? (e) => {
                  handle(onImagePointerUp)(e)
                  if (!zoom) return
                  setZoom(null)
                  handle(onImagePick)(e)
                }
              : undefined
          }
          onPointerCancel={() => setZoom(null)}
          onContextMenu={
            onImageContextMenu
              ? (e) => {
                  e.preventDefault()
                  handle(onImageContextMenu)(e)
                }
              : undefined
          }
        >
          {children}
          {zoom && (
            <g stroke="#22d3ee" strokeWidth={1}>
              <line
                x1={zoom.at.x - width / 40}
                y1={zoom.at.y}
                x2={zoom.at.x + width / 40}
                y2={zoom.at.y}
                vectorEffect="non-scaling-stroke"
              />
              <line
                x1={zoom.at.x}
                y1={zoom.at.y - width / 40}
                x2={zoom.at.x}
                y2={zoom.at.y + width / 40}
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )}
        </svg>
      </div>
      {(label || badge) && (
        <div className="pointer-events-none absolute inset-x-0 top-0 flex items-center gap-2 bg-gradient-to-b from-black/70 to-transparent px-3 py-2 text-xs">
          {label && <span className="font-medium text-white">{label}</span>}
          <span className="font-mono text-white/60">
            {width}×{height}
          </span>
          <div className="pointer-events-auto ml-auto flex items-center gap-2">{badge}</div>
        </div>
      )}
    </div>
  )
}
