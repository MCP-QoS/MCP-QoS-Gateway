import React from 'react'
import { Handle, Position, NodeProps } from '@xyflow/react'
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore'
import { useUIStore, UIState } from '../../../store/uiStore'

interface ControllerData {
  label: string
  sublabel?: string
  live: boolean
  [key: string]: unknown
}

export function ControllerNode({ data, id }: NodeProps) {
  const d = data as ControllerData
  const decision = useTelemetryStore((s: TelemetryState) => s.latestFrame?.controller)
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget)

  const isProbing = decision?.identifying
  const shifted   = (decision?.capacity_shift?.length ?? 0) > 0

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="flex flex-col gap-1 px-3 py-2.5 rounded-lg cursor-pointer select-none"
      style={{
        background: 'var(--panel2)',
        border: `1.5px solid ${shifted ? 'var(--warn)' : isProbing ? 'var(--accent)' : 'var(--line2)'}`,
        minWidth: 110,
      }}
    >
      <span className="text-xs font-semibold" style={{ color: shifted ? 'var(--warn)' : 'var(--accent)' }}>
        {d.label}
      </span>
      {d.sublabel && (
        <span className="text-[10px]" style={{ color: 'var(--dim)' }}>{d.sublabel}</span>
      )}
      <span className="text-[10px]" style={{ color: isProbing ? 'var(--warn)' : 'var(--dim)' }}>
        {isProbing ? '● probing' : shifted ? '⚡ shift' : decision ? '✓ steady' : '—'}
      </span>
      <Handle type="source" position={Position.Top} id="top" style={{ opacity: 0 }} />
      <Handle type="target" position={Position.Top} id="ttarget" style={{ opacity: 0 }} />
    </div>
  )
}
