import { Canvas } from '@react-three/fiber'
import { Line, OrbitControls } from '@react-three/drei'

import { HEAD_COLORS } from './headColors'

type Vec3 = number[]

/**
 * Small 3D preview of the head (metres, gaze direction = +Z), marker A at the origin.
 * Head coordinates are left-handed (X = the person's right), three.js is right-handed: X is negated.
 */
export function HeadPreview({
  markerB,
  tracked
}: {
  /** Offset of marker B from marker A in cm, null without a second marker. */
  markerB: Vec3 | null
  /** Offset of the tracked point from marker A in cm, null if the marker itself is sent. */
  tracked: Vec3 | null
}): React.JSX.Element {
  const s = (p: Vec3): [number, number, number] => [-p[0] / 100, p[1] / 100, p[2] / 100]
  const gazeFrom = tracked ? s(tracked) : ([0, 0, 0] as const)
  return (
    <Canvas camera={{ position: [0.22, 0.12, 0.3], fov: 40, near: 0.01, far: 10 }}>
      <color attach="background" args={['#0b1016']} />
      <ambientLight intensity={0.8} />
      <OrbitControls makeDefault enableDamping target={[0, -0.03, 0.02]} />
      <Line
        points={[
          [0, 0, 0],
          [-0.05, 0, 0]
        ]}
        color="#f87171"
        lineWidth={1.5}
      />
      <Line
        points={[
          [0, 0, 0],
          [0, 0.05, 0]
        ]}
        color="#4ade80"
        lineWidth={1.5}
      />
      <Line
        points={[
          [0, 0, 0],
          [0, 0, 0.05]
        ]}
        color="#60a5fa"
        lineWidth={1.5}
      />
      {/* gaze direction */}
      <Line
        points={[gazeFrom, [gazeFrom[0], gazeFrom[1], gazeFrom[2] + 0.15]]}
        color={HEAD_COLORS.tracked}
        lineWidth={1}
        dashed
        dashSize={0.012}
        gapSize={0.008}
      />
      {markerB && <Line points={[[0, 0, 0], s(markerB)]} color="#64748b" lineWidth={1} />}
      {tracked && <Line points={[[0, 0, 0], s(tracked)]} color="#64748b" lineWidth={1} />}
      <mesh>
        <sphereGeometry args={[0.008, 16, 16]} />
        <meshBasicMaterial color={HEAD_COLORS.markerA} />
      </mesh>
      {markerB && (
        <mesh position={s(markerB)}>
          <sphereGeometry args={[0.008, 16, 16]} />
          <meshBasicMaterial color={HEAD_COLORS.markerB} />
        </mesh>
      )}
      {tracked && (
        <mesh position={s(tracked)}>
          <octahedronGeometry args={[0.008]} />
          <meshBasicMaterial color={HEAD_COLORS.tracked} wireframe />
        </mesh>
      )}
    </Canvas>
  )
}
