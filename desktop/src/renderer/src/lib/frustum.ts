import * as THREE from 'three'

/** Frustum of a camera as a pyramid: apex (camera) + 4 corners at `depth` distance. */
export interface Pyramid {
  apex: THREE.Vector3
  corners: THREE.Vector3[]
  /** bounding planes, normals point inwards */
  planes: THREE.Plane[]
}

export interface FrustumPose {
  position: THREE.Vector3
  forward: THREE.Vector3
  up: THREE.Vector3
  hfovDeg: number
  vfovDeg: number
}

const EPS = 1e-6

export function pyramid(pose: FrustumPose, depth: number): Pyramid {
  const forward = pose.forward.clone().normalize()
  const up = pose.up.clone().normalize()
  const right = new THREE.Vector3().crossVectors(forward, up).normalize()
  const halfW = Math.tan(((pose.hfovDeg / 2) * Math.PI) / 180) * depth
  const halfH = Math.tan(((pose.vfovDeg / 2) * Math.PI) / 180) * depth
  const center = pose.position.clone().add(forward.clone().multiplyScalar(depth))
  const corners = [
    [-1, 1],
    [1, 1],
    [1, -1],
    [-1, -1]
  ].map(([sx, sy]) =>
    center
      .clone()
      .add(right.clone().multiplyScalar(sx * halfW))
      .add(up.clone().multiplyScalar(sy * halfH))
  )
  const inside = pose.position.clone().add(forward.clone().multiplyScalar(depth / 2))
  const planes = [
    ...corners.map((c, i) =>
      new THREE.Plane().setFromCoplanarPoints(pose.position, c, corners[(i + 1) % 4])
    ),
    new THREE.Plane().setFromCoplanarPoints(corners[0], corners[1], corners[2])
  ].map((p) => (p.distanceToPoint(inside) < 0 ? p.negate() : p))
  return { apex: pose.position.clone(), corners, planes }
}

function edges(p: Pyramid): [THREE.Vector3, THREE.Vector3][] {
  return [
    ...p.corners.map((c) => [p.apex, c] as [THREE.Vector3, THREE.Vector3]),
    ...p.corners.map((c, i) => [c, p.corners[(i + 1) % 4]] as [THREE.Vector3, THREE.Vector3])
  ]
}

const contains = (p: Pyramid, v: THREE.Vector3): boolean =>
  p.planes.every((plane) => plane.distanceToPoint(v) >= -1e-4)

/**
 * Vertices of the intersection of two frusta (= space both cameras see):
 * corners lying inside the other pyramid, plus the points where the edges pierce
 * the faces of the other. Both bodies are convex, so the convex hull of these
 * points is exactly the intersection. Empty = no intersection.
 */
export function intersectionPoints(a: Pyramid, b: Pyramid): THREE.Vector3[] {
  const points: THREE.Vector3[] = []
  for (const [p, q] of [
    [a, b],
    [b, a]
  ] as const) {
    for (const v of [p.apex, ...p.corners]) if (contains(q, v)) points.push(v.clone())
    for (const [s, e] of edges(p)) {
      const line = new THREE.Line3(s, e)
      for (const plane of q.planes) {
        const hit = plane.intersectLine(line, new THREE.Vector3())
        if (hit && contains(q, hit) && contains(p, hit)) points.push(hit)
      }
    }
  }
  // remove duplicate points (ConvexGeometry does not like duplicates)
  const unique: THREE.Vector3[] = []
  for (const v of points) if (!unique.some((u) => u.distanceToSquared(v) < EPS)) unique.push(v)
  return unique
}
