import React from 'react'
import { Handle, Position, NodeProps } from '@xyflow/react'
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore'
import { useUIStore, UIState } from '../../../store/uiStore'
import { HeatRing } from '../viz/HeatRing'
import { QueueStack } from '../viz/QueueStack'

interface PipelineStageData {
  label: string
  live: boolean
  [key: string]: unknown
}

export function PipelineStageNode({ data, id }: NodeProps) {
  const d = data as PipelineStageData
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame)
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget)

  const totalQueue = frame?.state
    ? Object.values(frame.state.per_tier).reduce((a, t) => a + t.mean_queue_ms, 0)
    : 0
  const utilization = Math.min(1, totalQueue / 200)

  const waiting = id === 'admission'
    ? Object.values(frame?.state?.config?.gates ?? {}).reduce((a, g) => a + g.waiting, 0)
    : 0

  const p99 = frame?.state?.per_tier['interactive']?.p99_ms

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="relative flex flex-col gap-1 px-3 py-2.5 rounded-lg cursor-pointer select-none"
      style={{
        background: 'var(--panel2)',
        border: '1.5px solid var(--accent)44',
        minWidth: 110,
        boxShadow: '0 0 10px rgb(var(--controller-rgb) / 0.1)',
      }}
    >
      <HeatRing utilization={utilization} color="var(--accent)" size={8} />
      <span className="text-xs font-semibold" style={{ color: 'var(--accent)' }}>{d.label}</span>
      {p99 !== undefined && id === 'wfq' && (
        <span className="text-[10px] tabular-nums" style={{ color: 'var(--muted)' }}>p99 {p99.toFixed(0)} ms</span>
      )}
      {waiting > 0 && <QueueStack waiting={waiting} />}
      <Handle type="target" position={Position.Left}   id="in"     style={{ opacity: 0 }} />
      <Handle type="source" position={Position.Right}  id="out"    style={{ opacity: 0 }} />
      <Handle type="source" position={Position.Bottom} id="bottom" style={{ opacity: 0 }} />
      <Handle type="target" position={Position.Top}    id="top-in" style={{ opacity: 0 }} />
    </div>
  )
}
