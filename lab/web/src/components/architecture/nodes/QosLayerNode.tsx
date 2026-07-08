import React from 'react'
import { NodeProps } from '@xyflow/react'

interface QosLayerData {
  label: string
  size?: { w: number; h: number }
  [key: string]: unknown
}

// The QoS LAYER container — the protagonist. A large translucent box drawn BEHIND the
// Classifier / WFQ / Admission / Adaptive-Controller stages, giving them a single visual
// identity: this is the layer the paper is about. Purely decorative: pointer-events are
// disabled so clicks fall through to the stage nodes on top.
export function QosLayerNode({ data }: NodeProps) {
  const d = data as QosLayerData
  const w = d.size?.w ?? 250
  const h = d.size?.h ?? 540
  return (
    <div
      style={{
        width: w,
        height: h,
        pointerEvents: 'none',
        borderRadius: 18,
        border: '1.5px solid rgba(185,140,255,0.45)',
        background:
          'radial-gradient(120% 90% at 50% 0%, rgba(185,140,255,0.10), rgba(185,140,255,0.02) 60%, transparent)',
        boxShadow: '0 0 40px rgba(185,140,255,0.10), inset 0 0 40px rgba(185,140,255,0.04)',
      }}
    >
      <span
        style={{
          position: 'absolute',
          top: 12,
          left: 14,
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: '0.18em',
          color: 'var(--accent)',
          textTransform: 'uppercase',
        }}
      >
        {d.label}
      </span>
      <span
        style={{
          position: 'absolute',
          bottom: 12,
          right: 14,
          fontSize: 9,
          letterSpacing: '0.1em',
          color: 'var(--dim)',
        }}
      >
        C-A · C-C · C-D
      </span>
    </div>
  )
}
