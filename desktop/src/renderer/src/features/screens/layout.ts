import type { ScreenLayout } from '@renderer/lib/queries'

export type Vec3 = [number, number, number]
type Point = ScreenLayout['points'][number]
type Spec = ScreenLayout['screens'][number]

export const fmtVec = (v: readonly number[] | null | undefined, digits = 1): string =>
  v ? v.map((x) => x.toFixed(digits)).join(' / ') : '–'

/** Point label shown in lists, selects and the 3D view: P1, P2, ... */
export const pointLabel = (index: number): string => `P${index + 1}`

export function newPointId(points: Point[]): string {
  let n = points.length + 1
  while (points.some((p) => p.id === `p${n}`)) n++
  return `p${n}`
}

/** A new screen on the first free display, 24" 16:9, no corners yet. */
export function newScreen(screens: Spec[]): Spec {
  let n = screens.length + 1
  while (screens.some((s) => s.id === `s${n}`)) n++
  const displays = new Set(screens.map((s) => s.display ?? 0))
  let display = 0
  while (displays.has(display)) display++
  return {
    id: `s${n}`,
    name: `Screen ${n}`,
    diagonal_in: 24,
    aspect: [16, 9],
    corners: {},
    attach: null,
    display: Math.min(display, 7),
    offset_cm: [0, 0, 0],
    rotation_deg: [0, 0, 0]
  }
}
