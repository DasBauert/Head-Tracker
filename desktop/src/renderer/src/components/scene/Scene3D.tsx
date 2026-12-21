import { useEffect, useMemo } from 'react'
import { Canvas } from '@react-three/fiber'
import { Grid, Line, OrbitControls } from '@react-three/drei'
import * as THREE from 'three'
import { ConvexGeometry } from 'three/examples/jsm/geometries/ConvexGeometry.js'

import type { Schemas } from '@renderer/lib/api'
import { intersectionPoints, pyramid, type FrustumPose } from '@renderer/lib/frustum'

type Vec3 = [number, number, number] | number[]
type CameraPose = Schemas['CameraPose']

/**
 * Tracking coordinates are left-handed (X right, Y up, Z forward - Unity's axes),
 * three.js is right-handed: Z is negated on the way into the scene, otherwise the
 * room is shown mirrored. The backend computes in cm, the scene in metres.
 */
const CM = 0.01
const toScene = (p: Vec3): THREE.Vector3 => new THREE.Vector3(p[0] * CM, p[1] * CM, -p[2] * CM)
/** A direction (unit vector) in tracking coordinates -> scene */
const toDir = (v: Vec3): THREE.Vector3 => new THREE.Vector3(v[0], v[1], -v[2])

const COLORS = {
  markerA: '#ef4444', // as in the camera image: red
  markerB: '#3b82f6', // blue
  eye: '#22c55e', // green
  camera: '#22d3ee', // cyan (accent)
  target: '#facc15',
  screen: '#a78bfa', // violet
  screenSelected: '#f0abfc',
  point: '#f97316' // orange
}

/** Range of the frusta: so far that they look practically "infinite". */
const FAR_M = 10

function framePose(pose: CameraPose): FrustumPose {
  return {
    position: toScene(pose.position),
    forward: toDir(pose.forward),
    up: toDir(pose.up),
    hfovDeg: pose.hfov_deg,
    vfovDeg: pose.vfov_deg
  }
}

function CameraFrustum({ pose, label }: { pose: CameraPose; label: string }): React.JSX.Element {
  const lines = useMemo(() => {
    const fp = framePose(pose)
    const up = fp.up.clone().normalize()
    const c = pyramid(fp, FAR_M).corners
    const top = c[0].clone().add(c[1]).multiplyScalar(0.5)
    const halfH = c[0].distanceTo(c[3]) / 2
    return {
      origin: fp.position,
      // label above the camera, not on it (camera A often sits at the world origin next to the axes)
      label: fp.position.clone().add(up.clone().multiplyScalar(0.2)),
      body: [
        ...c.map((p) => [fp.position, p]),
        [c[0], c[1], c[2], c[3], c[0]],
        // small triangle at the top = camera up
        [
          c[0]
            .clone()
            .lerp(c[1], 0.35)
            .add(up.clone().multiplyScalar(halfH * 0.05)),
          top.clone().add(up.clone().multiplyScalar(halfH * 0.35)),
          c[0]
            .clone()
            .lerp(c[1], 0.65)
            .add(up.clone().multiplyScalar(halfH * 0.05))
        ]
      ]
    }
  }, [pose])

  return (
    <group>
      {lines.body.map((points, i) => (
        <Line
          key={i}
          points={points}
          color={COLORS.camera}
          lineWidth={1.5}
          transparent
          opacity={0.85}
        />
      ))}
      <mesh position={lines.origin}>
        <sphereGeometry args={[0.025, 16, 16]} />
        <meshBasicMaterial color={COLORS.camera} />
      </mesh>
      <TextSprite text={label} position={lines.label} color={COLORS.camera} />
    </group>
  )
}

/** Space both cameras see (intersection of the frusta up to FAR_M) - only lightly tinted. */
function SharedView({ a, b }: { a: CameraPose; b: CameraPose }): React.JSX.Element | null {
  const geometry = useMemo(() => {
    const points = intersectionPoints(pyramid(framePose(a), FAR_M), pyramid(framePose(b), FAR_M))
    if (points.length < 4) return null
    try {
      return new ConvexGeometry(points)
    } catch {
      return null // degenerate intersection (e.g. flat)
    }
  }, [a, b])
  useEffect(() => () => geometry?.dispose(), [geometry])
  if (!geometry) return null
  return (
    <mesh geometry={geometry} renderOrder={-1}>
      <meshBasicMaterial
        color={COLORS.camera}
        transparent
        opacity={0.05}
        depthWrite={false}
        side={THREE.DoubleSide}
      />
    </mesh>
  )
}

/**
 * Suggested head at the eye point, oriented by the estimated head orientation
 * (gaze direction + up): head ellipsoid behind the eyes, eyes and nose in front,
 * plus a gaze ray.
 */
function Head({ eye, forward, up }: { eye: Vec3; forward: Vec3; up: Vec3 }): React.JSX.Element {
  const matrix = useMemo(() => {
    const f = toDir(forward).normalize()
    const u = toDir(up).normalize()
    const r = new THREE.Vector3().crossVectors(u, f).normalize()
    return new THREE.Matrix4().makeBasis(r, u, f).setPosition(toScene(eye))
  }, [eye, forward, up])
  return (
    <group matrix={matrix} matrixAutoUpdate={false}>
      <mesh position={[0, 0.02, -0.075]} scale={[0.075, 0.105, 0.1]}>
        <sphereGeometry args={[1, 24, 18]} />
        <meshStandardMaterial
          color={COLORS.eye}
          emissive={COLORS.eye}
          emissiveIntensity={0.35}
          transparent
          opacity={0.5}
          depthWrite={false}
        />
      </mesh>
      {[-0.032, 0.032].map((x) => (
        <mesh key={x} position={[x, 0, 0]}>
          <sphereGeometry args={[0.012, 12, 12]} />
          <meshStandardMaterial color="#e5e7eb" emissive={COLORS.eye} emissiveIntensity={0.3} />
        </mesh>
      ))}
      <mesh position={[0, -0.035, 0.015]} rotation={[Math.PI / 2, 0, 0]}>
        <coneGeometry args={[0.012, 0.035, 12]} />
        <meshStandardMaterial color={COLORS.eye} />
      </mesh>
      <Line
        points={[
          [0, 0, 0],
          [0, 0, 0.45]
        ]}
        color={COLORS.eye}
        lineWidth={2}
        dashed
        dashSize={0.03}
        gapSize={0.02}
      />
    </group>
  )
}

/**
 * Label as a sprite (always facing the camera), drawn on a canvas - without a
 * DOM overlay and without a font download (the CSP allows no external fonts).
 */
function TextSprite({
  text,
  position,
  color,
  scale = 0.25
}: {
  text: string
  position: THREE.Vector3
  color: string
  scale?: number
}): React.JSX.Element {
  const texture = useMemo(() => {
    const canvas = document.createElement('canvas')
    canvas.width = 64
    canvas.height = 64
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = 'rgba(0, 0, 0, 0.65)'
    ctx.beginPath()
    ctx.roundRect(8, 8, 48, 48, 10)
    ctx.fill()
    ctx.fillStyle = color
    ctx.font = 'bold 34px Cascadia Code, Consolas, monospace'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(text, 32, 34)
    const tex = new THREE.CanvasTexture(canvas)
    tex.colorSpace = THREE.SRGBColorSpace
    return tex
  }, [text, color])
  return (
    <sprite position={position} scale={[scale, scale, 1]}>
      <spriteMaterial map={texture} transparent depthTest={false} />
    </sprite>
  )
}

function Point({
  at,
  color,
  size = 0.03
}: {
  at: Vec3
  color: string
  size?: number
}): React.JSX.Element {
  return (
    <mesh position={toScene(at)}>
      <sphereGeometry args={[size, 20, 20]} />
      <meshStandardMaterial color={color} emissive={color} emissiveIntensity={0.6} />
    </mesh>
  )
}

type SolvedScreen = Schemas['SolvedScreenOut']

/** A screen: its visible area (lightly filled, front side brighter), outline and number. */
function ScreenRect({
  screen,
  label,
  selected
}: {
  screen: SolvedScreen
  label: string
  selected: boolean
}): React.JSX.Element | null {
  const shape = useMemo(() => {
    const c = screen.corners
    if (!c || !screen.center || !screen.into) return null
    const pts = [c.tl, c.tr, c.br, c.bl].map((p) => toScene(p))
    const geometry = new THREE.BufferGeometry().setFromPoints([
      pts[0],
      pts[1],
      pts[2],
      pts[0],
      pts[2],
      pts[3]
    ])
    geometry.computeVertexNormals()
    const center = toScene(screen.center)
    // short line from the centre towards the viewer = the side the image is on
    const towardsViewer = center.clone().add(toDir(screen.into).multiplyScalar(-0.12))
    const up = toDir(screen.up ?? [0, 1, 0])
    return {
      geometry,
      outline: [...pts, pts[0]],
      normal: [center, towardsViewer],
      label: toScene(c.tl).lerp(toScene(c.tr), 0.5).add(up.multiplyScalar(0.06))
    }
  }, [screen])
  useEffect(() => () => shape?.geometry.dispose(), [shape])
  if (!shape) return null
  const color = selected ? COLORS.screenSelected : COLORS.screen
  return (
    <group>
      <mesh geometry={shape.geometry}>
        <meshBasicMaterial
          color={color}
          transparent
          opacity={selected ? 0.3 : 0.16}
          side={THREE.DoubleSide}
          depthWrite={false}
        />
      </mesh>
      <Line points={shape.outline} color={color} lineWidth={selected ? 3 : 2} />
      <Line
        points={shape.normal}
        color={color}
        lineWidth={1.5}
        dashed
        dashSize={0.02}
        gapSize={0.015}
      />
      <TextSprite text={label} position={shape.label} color={color} scale={0.12} />
    </group>
  )
}

export interface ScenePoint {
  position: Vec3
  label?: string
  highlight?: boolean
}

export interface SceneScreens {
  screens: SolvedScreen[]
  selected?: string | null
  points?: ScenePoint[]
}

export interface SceneTracking {
  marker?: Vec3 | null
  marker2?: Vec3 | null
  eye?: Vec3 | null
  yawDeg?: number | null
  /** Head orientation (world): gaze direction and up - draws a head instead of just the point */
  headForward?: Vec3 | null
  headUp?: Vec3 | null
}

/**
 * Room view: both cameras (frusta), world axes at the origin, target point,
 * shared field of view and - while tracking - markers and head (eye point with
 * gaze direction).
 * Mouse: rotate (left), pan (right), zoom (wheel).
 */
export function Scene3D({
  geometry,
  tracking,
  target,
  screens
}: {
  /** Both cameras of the dual variant (none for the single variant) */
  geometry?: Schemas['Geometry'] | null
  tracking?: SceneTracking
  target?: Vec3
  screens?: SceneScreens
}): React.JSX.Element {
  const placed = useMemo(
    () => (screens?.screens ?? []).filter((s) => s.center && s.corners),
    [screens?.screens]
  )
  // start view: obliquely from above behind the cameras onto their centre - without
  // cameras from behind the viewer onto the screens
  const view = useMemo(() => {
    if (!geometry) {
      if (placed.length === 0)
        return { eye: toScene([-120, 120, -150]), look: toScene([0, 0, 100]) }
      const centre = placed
        .reduce((acc, s) => acc.add(toScene(s.center!)), new THREE.Vector3())
        .multiplyScalar(1 / placed.length)
      const into = placed
        .reduce((acc, s) => acc.add(toDir(s.into!)), new THREE.Vector3())
        .normalize()
      const eye = centre
        .clone()
        .sub(into.clone().multiplyScalar(1.6))
        .add(new THREE.Vector3(0, 0.8, 0))
      return { eye, look: centre }
    }
    const a = toScene(geometry.camera_a.position)
    const b = toScene(geometry.camera_b.position)
    const mid = a.clone().add(b).multiplyScalar(0.5)
    const look = mid
      .clone()
      .add(
        toDir(geometry.camera_a.forward)
          .add(toDir(geometry.camera_b.forward))
          .normalize()
          .multiplyScalar(1.5)
      )
    const span = Math.max(a.distanceTo(b), 1)
    const eye = mid
      .clone()
      .sub(
        look
          .clone()
          .sub(mid)
          .normalize()
          .multiplyScalar(span * 1.2)
      )
      .add(new THREE.Vector3(0, span * 0.9, 0))
    return { look, eye }
  }, [geometry, placed])

  const eye = tracking?.eye ?? null

  return (
    <Canvas camera={{ position: view.eye, fov: 45, near: 0.01, far: 200 }} dpr={[1, 2]}>
      <color attach="background" args={['#0b1016']} />
      <ambientLight intensity={0.6} />
      <directionalLight position={[3, 5, 2]} intensity={1} />
      <OrbitControls target={view.look} makeDefault enableDamping />
      <Grid
        args={[40, 40]}
        cellSize={0.1}
        sectionSize={1}
        cellColor="#1e2a36"
        sectionColor="#2b3b4c"
        fadeDistance={30}
        infiniteGrid
      />
      {/* world axes in tracking coordinates: X red, Y green, Z blue (30 cm each) */}
      <Line
        points={[
          [0, 0, 0],
          [0.3, 0, 0]
        ]}
        color="#f87171"
        lineWidth={2}
      />
      <Line
        points={[
          [0, 0, 0],
          [0, 0.3, 0]
        ]}
        color="#4ade80"
        lineWidth={2}
      />
      <Line
        points={[
          [0, 0, 0],
          [0, 0, -0.3]
        ]}
        color="#60a5fa"
        lineWidth={2}
      />

      {geometry && (
        <>
          <CameraFrustum pose={geometry.camera_a} label="A" />
          <CameraFrustum pose={geometry.camera_b} label="B" />
          <SharedView a={geometry.camera_a} b={geometry.camera_b} />
        </>
      )}
      {screens?.screens.map((s, i) => (
        <ScreenRect
          key={s.id}
          screen={s}
          label={String(i + 1)}
          selected={screens.selected === s.id}
        />
      ))}
      {screens?.points?.map((p, i) => (
        <group key={i}>
          <Point
            at={p.position}
            color={p.highlight ? '#fde047' : COLORS.point}
            size={p.highlight ? 0.018 : 0.012}
          />
          {p.label && (
            <TextSprite
              text={p.label}
              position={toScene(p.position).add(new THREE.Vector3(0, 0.05, 0))}
              color={COLORS.point}
              scale={0.08}
            />
          )}
        </group>
      ))}
      {target && <Point at={target} color={COLORS.target} size={0.02} />}

      {tracking?.marker && <Point at={tracking.marker} color={COLORS.markerA} />}
      {tracking?.marker2 && <Point at={tracking.marker2} color={COLORS.markerB} size={0.025} />}
      {eye && tracking?.headForward && tracking.headUp ? (
        <Head eye={eye} forward={tracking.headForward} up={tracking.headUp} />
      ) : (
        eye && <Point at={eye} color={COLORS.eye} />
      )}
    </Canvas>
  )
}
