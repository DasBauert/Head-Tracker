export type Rect = [number, number, number, number]
export type Size = [number, number]

/** Convert zones from their reference size to another image size (like color_detect in the backend). */
export function scaleRects(rects: Rect[], from: Size | null | undefined, to: Size): Rect[] {
  if (!from || (from[0] === to[0] && from[1] === to[1])) return rects
  const sx = to[0] / from[0]
  const sy = to[1] / from[1]
  return rects.map(
    ([x1, y1, x2, y2]) =>
      [Math.round(x1 * sx), Math.round(y1 * sy), Math.round(x2 * sx), Math.round(y2 * sy)] as Rect
  )
}

/** Rectangle from two points, clamped to the image; null if smaller than minSize (misclick). */
export function makeRect(
  p: { x: number; y: number },
  q: { x: number; y: number },
  size: Size,
  minSize = 5
): Rect | null {
  const x1 = Math.max(0, Math.round(Math.min(p.x, q.x)))
  const y1 = Math.max(0, Math.round(Math.min(p.y, q.y)))
  const x2 = Math.min(size[0], Math.round(Math.max(p.x, q.x)))
  const y2 = Math.min(size[1], Math.round(Math.max(p.y, q.y)))
  return x2 - x1 < minSize || y2 - y1 < minSize ? null : [x1, y1, x2, y2]
}

/** Index of the topmost (most recently drawn) zone under the point, otherwise -1. */
export function zoneAt(rects: Rect[], x: number, y: number): number {
  for (let i = rects.length - 1; i >= 0; i--) {
    const [x1, y1, x2, y2] = rects[i]
    if (
      x >= Math.min(x1, x2) &&
      x <= Math.max(x1, x2) &&
      y >= Math.min(y1, y2) &&
      y <= Math.max(y1, y2)
    )
      return i
  }
  return -1
}
