import React from 'react'
import { useTelemetryStore } from '../../../store/telemetryStore'

export function ControllerBadge() {
  const decision = useTelemetryStore(s => s.latestFrame?.controller)
  const qos = useTelemetryStore(s => s.latestFrame?.state?.config.qos_enabled)
  const caps = useTelemetryStore(s => s.latestFrame?.state?.config.gates)

  if (!decision && qos === undefined) return null

  return (
    <div
      className="absolute bottom-3 right-3 p-3 rounded-xl z-10 min-w-[160px]"
      style={{
        background: 'var(--glass)',
        backdropFilter: 'blur(12px)',
        border: '1px solid var(--line2)',
      }}
    >
      <div className="flex items-center gap-2 mb-2">
        <span
          className="w-2 h-2 rounded-full"
          style={{ background: qos ? 'var(--int)' : 'var(--dim)' }}
        />
        <span className="text-[10px] font-semibold uppercase tracking-widest" style={{ color: 'var(--dim)' }}>
          QoS {qos ? 'ON' : 'OFF'}
        </span>
      </div>
      {caps && Object.entries(caps).map(([backend, gate]) => (
        <div key={backend} className="flex items-center justify-between gap-4 text-[10px]">
          <span style={{ color: 'var(--muted)' }}>{backend}</span>
          <span className="tabular-nums" style={{ color: 'var(--accent)' }}>
            cap {gate.capacity} · {gate.in_flight} active
          </span>
        </div>
      ))}
      {decision?.identifying && (
        <div className="mt-2 text-[10px]" style={{ color: 'var(--warn)' }}>● identifying capacity…</div>
      )}
      {(decision?.capacity_shift?.length ?? 0) > 0 && (
        <div className="mt-1 text-[10px]" style={{ color: 'var(--bad)' }}>
          ⚡ shift: {decision!.capacity_shift!.join(', ')}
        </div>
      )}
    </div>
  )
}
