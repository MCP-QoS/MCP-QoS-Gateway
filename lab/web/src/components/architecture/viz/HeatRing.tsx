import React from 'react'

interface HeatRingProps {
  utilization: number  // 0–1
  color: string
  size?: number        // diameter in px
}

export function HeatRing({ utilization, color, size = 10 }: HeatRingProps) {
  const r = size / 2
  const circ = 2 * Math.PI * r
  const dash = circ * Math.min(1, utilization)

  return (
    <svg
      width={size + 4}
      height={size + 4}
      className="absolute top-2 right-2"
      style={{ overflow: 'visible' }}
    >
      {/* Track */}
      <circle cx={r + 2} cy={r + 2} r={r} fill="none" stroke="var(--line2)" strokeWidth={2} />
      {/* Fill */}
      <circle
        cx={r + 2} cy={r + 2} r={r}
        fill="none"
        stroke={color}
        strokeWidth={2}
        strokeDasharray={`${dash} ${circ}`}
        strokeLinecap="round"
        transform={`rotate(-90 ${r + 2} ${r + 2})`}
        style={{ transition: 'stroke-dasharray 0.4s ease, stroke 0.4s ease' }}
      />
    </svg>
  )
}
