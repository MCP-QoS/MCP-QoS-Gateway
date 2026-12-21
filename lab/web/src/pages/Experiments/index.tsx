import React, { useState } from 'react'
import { useExperimentStore } from '../../store/experimentStore'
import { streamExperiment } from '../../services/experimentSocket'
import { api } from '../../services/api'
import { useSessionStore } from '../../store/sessionStore'

const GATE_EXPERIMENTS = [
  { id: 'e6', label: 'E6 — Queueing model (Gate G3)', desc: 'Saturating sweep vs. MVA prediction' },
  { id: 'e7', label: 'E7 — QPC controller (Gate G4)', desc: 'Cliff + mismatch regime comparison' },
  { id: 'e8', label: 'E8 — Simulator (Gate G5)',      desc: 'DES engine vs. real backend validation' },
  { id: 'e9', label: 'E9 — Mid-run shift (Gate G6)',  desc: 'Static vs. QPC under capacity shift' },
]

export function Experiments() {
  const { activeExperiment, logs, status } = useExperimentStore()
  const [interactive, setInteractive] = useState(8)
  const [batch, setBatch]             = useState(28)
  const [background, setBackground]   = useState(28)
  const [calls, setCalls]             = useState(12)
  const { setLoadRunning } = useSessionStore()

  const runCustom = async () => {
    await api.load.start(interactive, batch, background)
    setLoadRunning(true)
  }

  const runGate = (expId: string) => streamExperiment(expId)

  const Lbl = ({ children }: { children: React.ReactNode }) => (
    <label className="text-[10px] uppercase tracking-widest font-semibold" style={{ color: 'var(--dim)' }}>{children}</label>
  )

  const RangeRow = ({ label, value, onChange, min, max }: { label: string; value: number; onChange: (v: number) => void; min?: number; max?: number }) => (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between">
        <Lbl>{label}</Lbl>
        <span className="text-xs tabular-nums font-semibold" style={{ color: 'var(--int)' }}>{value}</span>
      </div>
      <input
        type="range" min={min ?? 1} max={max ?? 64} value={value}
        onChange={e => onChange(Number(e.target.value))}
        className="w-full accent-interactive h-1.5 rounded-full"
        style={{ accentColor: 'var(--int)' }}
      />
    </div>
  )

  return (
    <div className="h-full flex gap-0 overflow-hidden" style={{ color: 'var(--ink)' }}>
      {/* Left panel */}
      <div className="w-64 shrink-0 flex flex-col gap-4 p-4 border-r overflow-y-auto" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
        <div>
          <h2 className="text-sm font-semibold">Experiment Studio</h2>
          <p className="text-[11px] mt-0.5" style={{ color: 'var(--muted)' }}>Configure and launch load runs</p>
        </div>

        {/* Custom load builder */}
        <div className="rounded-lg p-3 flex flex-col gap-3" style={{ background: 'var(--panel2)', border: '1px solid var(--line)' }}>
          <Lbl>Load Generator</Lbl>
          <RangeRow label="Interactive agents" value={interactive} onChange={setInteractive} />
          <RangeRow label="Batch agents"       value={batch}       onChange={setBatch} />
          <RangeRow label="Background agents"  value={background}  onChange={setBackground} />
          <button
            onClick={runCustom}
            className="w-full py-1.5 rounded text-xs font-semibold mt-1"
            style={{ background: 'var(--int)', color: '#000' }}
          >
            Run load
          </button>
          <button
            onClick={() => api.load.stop()}
            className="w-full py-1.5 rounded text-xs font-semibold"
            style={{ background: 'rgba(255,93,93,0.15)', color: 'var(--bad)', border: '1px solid rgba(255,93,93,0.3)' }}
          >
            Stop load
          </button>
        </div>

        {/* Gate experiments */}
        <div className="flex flex-col gap-2">
          <Lbl>Gate Experiments</Lbl>
          {GATE_EXPERIMENTS.map(exp => (
            <button
              key={exp.id}
              onClick={() => runGate(exp.id)}
              disabled={activeExperiment !== null}
              className="text-left px-3 py-2 rounded-lg text-xs flex flex-col gap-0.5 disabled:opacity-40 transition-colors hover:bg-white/5"
              style={{ background: 'var(--panel2)', border: '1px solid var(--line2)' }}
            >
              <span className="font-semibold" style={{ color: 'var(--accent)' }}>{exp.label}</span>
              <span style={{ color: 'var(--dim)' }}>{exp.desc}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Console */}
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="flex items-center justify-between px-4 py-2 border-b shrink-0" style={{ borderColor: 'var(--line)' }}>
          <span className="text-xs font-semibold" style={{ color: 'var(--dim)' }}>Console</span>
          <div className="flex items-center gap-2">
            {activeExperiment && (
              <span className="flex items-center gap-1.5 text-[10px]" style={{ color: 'var(--int)' }}>
                <span className="w-1.5 h-1.5 rounded-full animate-pulse" style={{ background: 'var(--int)' }} />
                running: {activeExperiment}
              </span>
            )}
            <button onClick={() => useExperimentStore.getState().clearLogs()}
              className="text-[10px] px-2 py-0.5 rounded"
              style={{ background: 'var(--line)', color: 'var(--muted)' }}>
              clear
            </button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-4 font-mono text-[11px] leading-relaxed" style={{ color: 'var(--int)', background: '#000' }}>
          {logs.length === 0 ? (
            <span style={{ color: 'var(--dim)' }}>Welcome to the MCP-QoS Research Laboratory.<br />Launch a load run or gate experiment to see output here.</span>
          ) : (
            logs.map((line, i) => <div key={i}>{line}</div>)
          )}
        </div>
      </div>
    </div>
  )
}
