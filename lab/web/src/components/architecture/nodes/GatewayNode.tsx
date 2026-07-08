import React from 'react'
import { Handle, Position, NodeProps } from '@xyflow/react'
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore'
import { useUIStore, UIState } from '../../../store/uiStore'
import { Network } from 'lucide-react'

interface GatewayData {
  label: string
  sublabel?: string
  live: boolean
  [key: string]: unknown
}

// The MCP-QoS Gateway = the ingress (the proxy). Everything a client sends enters here
// before the QoS layer classifies, queues, and admits it.
export function GatewayNode({ data, id }: NodeProps) {
  const d = data as GatewayData
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame)
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget)

  const totalRps = frame?.state
    ? Object.values(frame.state.per_tier).reduce((a, t) => a + t.rate_rps, 0)
    : 0
  const qos = frame?.state?.config?.qos_enabled

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="flex flex-col gap-1 px-3 py-2.5 rounded-xl cursor-pointer select-none"
      style={{
        background: 'linear-gradient(180deg, rgba(185,140,255,0.12), var(--panel2))',
        border: '1.5px solid var(--accent)',
        minWidth: 128,
        boxShadow: '0 0 18px rgba(185,140,255,0.18)',
      }}
    >
      <div className="flex items-center gap-2">
        <Network size={13} style={{ color: 'var(--accent)' }} />
        <span className="text-xs font-bold" style={{ color: 'var(--ink)' }}>{d.label}</span>
      </div>
      {d.sublabel && <span className="text-[9px]" style={{ color: 'var(--dim)' }}>{d.sublabel}</span>}
      <div className="flex items-center justify-between text-[10px] font-mono pt-0.5">
        <span style={{ color: qos ? 'var(--int)' : 'var(--muted)' }}>{qos ? 'QoS ON' : 'passthrough'}</span>
        <span style={{ color: 'var(--muted)' }}>{totalRps.toFixed(0)} rps</span>
      </div>
      <Handle type="target" position={Position.Left}  style={{ opacity: 0 }} />
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  )
}
