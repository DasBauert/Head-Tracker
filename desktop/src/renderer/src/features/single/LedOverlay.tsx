import { LED_COLORS, TRACKED_COLOR } from './rig/rigConstants'

export interface LedResult {
  /** all bright blobs (x, y, area) */
  points?: number[][]
  /** image point per rig LED, order as in the rig editor */
  leds?: number[][] | null
  /** tracked point projected into the image */
  tracked_px?: number[] | null
}

/**
 * Overlay of the IR LEDs (image pixels): all bright blobs grey dashed, the
 * assigned LEDs in the colours of the rig editor (with number), plus the
 * tracked point as a crosshair. Optionally the calibration origin.
 */
export function LedOverlay({
  width,
  height,
  result,
  center
}: {
  width: number
  height: number
  result: LedResult | null
  center?: number[] | null
}): React.JSX.Element {
  const r = Math.max(width, height) / 60
  const stroke = Math.max(width, height) / 320
  const leds = result?.leds
  const tp = result?.tracked_px

  return (
    <>
      {center && (
        <g stroke="#e5e7eb" strokeWidth={stroke} opacity={0.5}>
          <line x1={center[0] - r * 2} y1={center[1]} x2={center[0] + r * 2} y2={center[1]} />
          <line x1={center[0]} y1={center[1] - r * 2} x2={center[0]} y2={center[1] + r * 2} />
        </g>
      )}
      {result?.points?.map((p, i) => (
        <circle
          key={i}
          cx={p[0]}
          cy={p[1]}
          r={r * 1.4}
          fill="none"
          stroke="#9ca3af"
          strokeWidth={stroke}
          strokeDasharray={`${stroke * 3} ${stroke * 2}`}
        />
      ))}
      {leds && (
        <polygon
          points={leds.map((p) => `${p[0]},${p[1]}`).join(' ')}
          fill="none"
          stroke="#9ca3af"
          strokeWidth={stroke}
          opacity={0.6}
        />
      )}
      {leds?.map((p, i) => (
        <g key={i}>
          <circle
            cx={p[0]}
            cy={p[1]}
            r={r}
            fill="none"
            stroke={LED_COLORS[i]}
            strokeWidth={stroke * 2}
          />
          <text
            x={p[0] + r * 1.3}
            y={p[1] - r * 1.1}
            fill={LED_COLORS[i]}
            fontSize={r * 1.6}
            fontWeight="bold"
          >
            {i + 1}
          </text>
        </g>
      ))}
      {tp && (
        <g stroke={TRACKED_COLOR} strokeWidth={stroke * 1.5}>
          <circle cx={tp[0]} cy={tp[1]} r={r * 0.7} fill="none" />
          <line x1={tp[0] - r * 1.4} y1={tp[1]} x2={tp[0] + r * 1.4} y2={tp[1]} />
          <line x1={tp[0]} y1={tp[1] - r * 1.4} x2={tp[0]} y2={tp[1] + r * 1.4} />
        </g>
      )}
    </>
  )
}
