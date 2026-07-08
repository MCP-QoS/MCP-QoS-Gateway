import React from 'react'
import { Handle, Position, NodeProps } from '@xyflow/react'

interface ModeledData {
  label: string
  [key: string]: unknown
}

export function ModeledNode({ data }: NodeProps) {
  const d = data as ModeledData
  return (
    <div
      className="flex flex-col gap-1 px-3 py-2 rounded-lg"
      style={{
        background: 'var(--panel)',
        border: '1px dashed var(--line2)',
        minWidth: 90,
        opacity: 0.4,
      }}
    >
      <span className="text-[11px] font-medium" style={{ color: 'var(--dim)' }}>{d.label}</span>
      <span className="text-[10px]" style={{ color: 'var(--dim)' }}>modeled</span>
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
    </div>
  )
}
