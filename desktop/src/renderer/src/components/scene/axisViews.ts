/** Values shared by the orthographic point editors (rig, head geometry). */

export type Vec3 = [number, number, number]
export type Axis = 0 | 1 | 2

export interface ViewDef {
  id: 'front' | 'side' | 'top'
  /** horizontal / vertical axis and whether it runs reversed in the image */
  h: Axis
  v: Axis
  hSign: 1 | -1
  vSign: 1 | -1
  /** where the camera is (arrow at the edge) */
  camera?: 'right' | 'bottom'
}

/**
 * Three views, coordinates as the camera sees the object (X right, Y up, Z towards the camera):
 * front = as the camera sees it, side = camera on the right, top = camera at the bottom.
 */
export const VIEWS: ViewDef[] = [
  { id: 'front', h: 0, v: 1, hSign: 1, vSign: -1 },
  { id: 'side', h: 2, v: 1, hSign: 1, vSign: -1, camera: 'right' },
  { id: 'top', h: 0, v: 2, hSign: 1, vSign: 1, camera: 'bottom' }
]

/**
 * The same views of a head looking at the camera. Head X is the person's right,
 * which is left in the camera image - so X runs right to left here.
 */
export const HEAD_VIEWS: ViewDef[] = VIEWS.map((v) => (v.h === 0 ? { ...v, hSign: -1 } : v))

export interface AxisPoint {
  at: Vec3
  color: string
  /** text on the dot */
  label?: string
  /** drawn as a crosshair below the dots (tracked point) */
  cross?: boolean
  /** cannot be dragged or typed */
  fixed?: boolean
}
