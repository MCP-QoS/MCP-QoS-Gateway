import React from 'react'
import { Handle, Position, NodeProps } from '@xyflow/react'
import { tierColors } from '../../../theme/tiers'
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore'
import { useUIStore, UIState } from '../../../store/uiStore'
import { HeatRing } from '../viz/HeatRing'
import { Tier } from '../../../types'

interface ClientClusterData {
  label: string
  sublabel?: string
  tier: Tier
  live: boolean
  [key: string]: unknown
}

export function ClientClusterNode({ data, id }: NodeProps) {
  const d = data as ClientClusterData
  const color = tierColors[d.tier] ?? '#888'
  const stat = useTelemetryStore((s: TelemetryState) => s.latestFrame?.state?.per_tier[d.tier])
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget)

  const utilization = stat ? Math.min(1, stat.p99_ms / 300) : 0

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="relative flex flex-col gap-0.5 px-3 py-2 rounded-lg cursor-pointer select-none transition-all"
      style={{
        background: 'var(--panel2)',
        border: `1.5px solid ${color}44`,
        minWidth: 130,
        boxShadow: `0 0 12px ${color}22`,
      }}
    >
      <HeatRing utilization={utilization} color={color} size={8} />
      <span className="text-xs font-semibold" style={{ color }}>{d.label}</span>
      {d.sublabel && (
        <span className="text-[10px]" style={{ color: 'var(--dim)' }}>{d.sublabel}</span>
      )}
      {stat && (
        <span className="text-[10px] tabular-nums mt-0.5" style={{ color: 'var(--muted)' }}>
          {stat.rate_rps.toFixed(1)} rps
        </span>
      )}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  )
}
