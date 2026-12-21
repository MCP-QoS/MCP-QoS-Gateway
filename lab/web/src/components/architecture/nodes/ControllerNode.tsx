import React from 'react'
import { Handle, Position, NodeProps } from '@xyflow/react'
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore'
import { useUIStore, UIState } from '../../../store/uiStore'
import { Cpu } from 'lucide-react'

interface ControllerData {
  label: string
  sublabel?: string
  live: boolean
  [key: string]: unknown
}

// Derive a human-readable decision + reason from the real controller decision stream
// (probe phase, applied caps, change-point / capacity-shift flags). No invented numbers.
function explain(dec: any) {
  if (!dec) return { status: 'idle', color: 'var(--dim)', decision: 'controller not running', reason: '' }
  if (dec.capacity_shift?.length)
    return { status: 'shift', color: 'var(--warn)', decision: `re-identify ${dec.capacity_shift.join(', ')}`,
             reason: 'throughput fell at the settled cap' }
  if (dec.regime_change)
    return { status: 'regime', color: 'var(--warn)', decision: 're-identify capacity',
             reason: 'arrival-rate change-point' }
  if (dec.identifying) {
    const pg = dec.probe?.postgres ?? Object.values(dec.probe ?? {})[0]
    return { status: 'probing', color: 'var(--accent)', decision: 'probing capacity',
             reason: pg ? `sweeping cap → ${pg.cap}` : 'locating backend concurrency' }
  }
  if (dec.placement_changed)
    return { status: 'placed', color: 'var(--int)', decision: 'placement updated',
             reason: 'predicted objective improved' }
  return { status: 'steady', color: 'var(--int)', decision: 'holding placement', reason: 'SLO within target' }
}

export function ControllerNode({ data, id }: NodeProps) {
  const d = data as ControllerData
  const dec = useTelemetryStore((s: TelemetryState) => s.latestFrame?.controller)
  const running = useTelemetryStore((s: TelemetryState) => s.latestFrame?.stack?.controller)
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget)

  const e = explain(running ? dec : null)
  const caps = dec?.applied?.caps ?? {}

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="flex flex-col gap-1 px-3 py-2 rounded-xl cursor-pointer select-none"
      style={{
        background: 'linear-gradient(180deg, rgb(var(--controller-rgb) / 0.10), var(--panel2))',
        border: `1.5px solid ${e.color}`,
        width: 186,
        boxShadow: e.status === 'steady' || e.status === 'idle'
          ? 'none' : `0 0 16px ${e.color}33`,
      }}
    >
      <div className="flex items-center gap-1.5">
        <Cpu size={12} style={{ color: 'var(--accent)' }} />
        <span className="text-xs font-bold" style={{ color: 'var(--ink)' }}>{d.label}</span>
        <span className="ml-auto text-[9px] font-mono" style={{ color: e.color }}>● {e.status}</span>
      </div>

      <div className="text-[10px] font-mono leading-tight" style={{ color: 'var(--ink)' }}>
        {e.decision}
      </div>
      {e.reason && (
        <div className="text-[9px] leading-tight" style={{ color: 'var(--dim)' }}>{e.reason}</div>
      )}

      {Object.keys(caps).length > 0 && (
        <div className="flex flex-wrap gap-1 pt-0.5">
          {Object.entries(caps).map(([b, c]) => (
            <span key={b} className="text-[8.5px] font-mono px-1.5 py-0.5 rounded"
              style={{ background: 'rgb(var(--controller-rgb) / 0.12)', color: 'var(--accent)' }}>
              {b.replace('external_api', 'api')}:{c as number}
            </span>
          ))}
        </div>
      )}

      <Handle type="source" position={Position.Top}    id="top"     style={{ opacity: 0 }} />
      <Handle type="target" position={Position.Top}    id="ttarget" style={{ opacity: 0 }} />
    </div>
  )
}
