import { Canvas } from '@react-three/fiber'
import { Line, OrbitControls } from '@react-three/drei'

import { LED_COLORS, TRACKED_COLOR } from '@renderer/features/single/rig/rigConstants'
import type { Vec3 } from './axisViews'

interface Rig {
  leds: Vec3[]
  tracked_point: Vec3
}

/** Small 3D preview (metres, camera direction = +Z): LEDs, triangle, tracked point, axes. */
export function RigPreview({ rig }: { rig: Rig }): React.JSX.Element {
  const s = (p: Vec3): [number, number, number] => [p[0] / 100, p[1] / 100, p[2] / 100]
  return (
    <Canvas camera={{ position: [0.35, 0.25, 0.55], fov: 40, near: 0.01, far: 10 }}>
      <color attach="background" args={['#0b1016']} />
      <ambientLight intensity={0.8} />
      <OrbitControls makeDefault enableDamping target={[0, 0.05, 0]} />
      <Line
        points={[
          [0, 0, 0],
          [0.1, 0, 0]
        ]}
        color="#f87171"
        lineWidth={1.5}
      />
      <Line
        points={[
          [0, 0, 0],
          [0, 0.1, 0]
        ]}
        color="#4ade80"
        lineWidth={1.5}
      />
      <Line
        points={[
          [0, 0, 0],
          [0, 0, 0.1]
        ]}
        color="#60a5fa"
        lineWidth={1.5}
      />
      <Line
        points={[
          [0, 0, 0.12],
          [0, 0, 0.3]
        ]}
        color="#22d3ee"
        lineWidth={1}
        dashed
        dashSize={0.02}
        gapSize={0.015}
      />
      <Line points={[...rig.leds.map(s), s(rig.leds[0])]} color="#64748b" lineWidth={1} />
      {rig.leds.map((p, i) => (
        <mesh key={i} position={s(p)}>
          <sphereGeometry args={[0.012, 16, 16]} />
          <meshBasicMaterial color={LED_COLORS[i]} />
        </mesh>
      ))}
      <mesh position={s(rig.tracked_point)}>
        <octahedronGeometry args={[0.01]} />
        <meshBasicMaterial color={TRACKED_COLOR} wireframe />
      </mesh>
    </Canvas>
  )
}
