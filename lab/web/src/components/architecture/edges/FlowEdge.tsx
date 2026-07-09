import React from 'react'
import { BaseEdge, getBezierPath, EdgeProps } from '@xyflow/react'

// A live request edge: the base line plus a few glowing packets that travel along it,
// coloured by tier (client edges) or accent (pipeline edges). This is what makes the
// twin feel alive — every edge shows requests in motion, not a static arrow.
export function FlowEdge({
  id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data,
}: EdgeProps) {
  const [edgePath] = getBezierPath({
    sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
  })
  const color = (data?.color as string) ?? 'var(--accent)'
  const dur = (data?.dur as number) ?? 2.1
  // 3 staggered packets per edge
  const packets = [0, 0.33, 0.66]

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        style={{ stroke: 'var(--line2)', strokeWidth: 1.3, opacity: 0.55 }}
      />
      {packets.map((offset, i) => (
        <circle key={i} r={2.7} fill={color} style={{ filter: `drop-shadow(0 0 3px ${color})` }}>
          <animateMotion
            dur={`${dur}s`}
            begin={`${offset * dur}s`}
            repeatCount="indefinite"
            path={edgePath}
            keyPoints="0;1"
            keyTimes="0;1"
            calcMode="linear"
          />
        </circle>
      ))}
    </>
  )
}
