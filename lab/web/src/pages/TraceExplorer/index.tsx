import React, { useEffect, useState, useCallback } from 'react'
import { api } from '../../services/api'
import { TraceSample, Tier } from '../../types'
import { tierColors } from '../../theme/tiers'

const SEGMENTS: { key: keyof TraceSample; color: string; label: string }[] = [
  { key: 'serialize_ms',    color: 'var(--batch)', label: 'serialize' },
  { key: 'queue_ms',        color: 'var(--controller)', label: 'WFQ queue' },
  { key: 'server_exec_ms',  color: 'var(--interactive)', label: 'server exec' },
  { key: 'parse_ms',        color: 'var(--warning)', label: 'parse' },
  { key: 'proxy_overhead_ms', color: 'var(--background-tier)', label: 'overhead' },
]

function WaterfallRow({ sample, maxTotal }: { sample: TraceSample; maxTotal: number }) {
  const tierColor = tierColors[sample.tier] ?? '#888'
  const total = sample.total_ms

  let offset = 0
  const bars = SEGMENTS.map(seg => {
    const val = Number(sample[seg.key]) || 0
    const pct = (val / maxTotal) * 100
    const left = (offset / maxTotal) * 100
    offset += val
    return { ...seg, val, pct, left }
  })

  return (
    <div className="flex items-center gap-3 group py-0.5 hover:bg-white/3 px-3 rounded">
      {/* Tier + label */}
      <span
        className="shrink-0 w-8 text-[10px] font-bold uppercase"
        style={{ color: tierColor }}
      >{sample.tier.slice(0, 4)}</span>
      <span
        className="shrink-0 w-28 text-[10px] truncate"
        style={{ color: 'var(--muted)' }}
        title={`${sample.tool} → ${sample.backend_id}`}
      >{sample.tool} {sample.backend_id}</span>

      {/* Bar */}
      <div className="relative flex-1 h-4 rounded overflow-hidden" style={{ background: 'var(--line)' }}>
        {bars.map(b => b.val > 0 && (
          <div
            key={b.key as string}
            className="absolute top-0 h-full"
            style={{
              left: `${b.left}%`,
              width: `${b.pct}%`,
              background: b.color,
              opacity: 0.85,
            }}
            title={`${b.label}: ${b.val.toFixed(2)} ms`}
          />
        ))}
      </div>

      {/* Total */}
      <span className="shrink-0 w-14 text-right text-[10px] tabular-nums" style={{ color: 'var(--muted)' }}>
        {total.toFixed(1)} ms
      </span>
    </div>
  )
}

export function TraceExplorer() {
  const [traces, setTraces] = useState<TraceSample[]>([])
  const [filter, setFilter] = useState<Tier | 'all'>('all')

  const load = useCallback(async () => {
    try {
      const { traces: t } = await api.traces.list(200)
      setTraces(t.reverse())
    } catch { /* backend not up */ }
  }, [])

  useEffect(() => { load(); const id = setInterval(load, 3000); return () => clearInterval(id) }, [load])

  const filtered = filter === 'all' ? traces : traces.filter(t => t.tier === filter)
  const maxTotal = Math.max(...filtered.map(t => t.total_ms), 1)

  return (
    <div className="h-full flex flex-col overflow-hidden" style={{ color: 'var(--ink)' }}>
      {/* Header */}
      <div className="flex items-center gap-4 px-4 py-2.5 border-b shrink-0" style={{ borderColor: 'var(--line)' }}>
        <div>
          <h2 className="text-sm font-semibold">Trace Explorer</h2>
          <p className="text-[10px]" style={{ color: 'var(--muted)' }}>Per-request latency decomposition (CN5) — newest first. Each bar = serialize · WFQ queue · server exec · parse · overhead</p>
        </div>
        <div className="flex items-center gap-2 ml-auto">
          {/* Segment legend */}
          {SEGMENTS.map(s => (
            <span key={s.label} className="flex items-center gap-1 text-[10px]" style={{ color: 'var(--muted)' }}>
              <span className="w-2 h-2 rounded-sm" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
          {/* Tier filter */}
          <select
            value={filter}
            onChange={e => setFilter(e.target.value as any)}
            className="ml-3 text-[10px] rounded px-2 py-1"
            style={{ background: 'var(--panel2)', border: '1px solid var(--line2)', color: 'var(--muted)' }}
          >
            <option value="all">all tiers</option>
            <option value="interactive">interactive</option>
            <option value="batch">batch</option>
            <option value="background">background</option>
          </select>
          <button onClick={load}
            className="text-[10px] px-2 py-1 rounded"
            style={{ background: 'var(--line)', color: 'var(--muted)' }}>
            refresh
          </button>
        </div>
      </div>

      {/* Waterfall rows */}
      <div className="flex-1 overflow-y-auto py-2">
        {filtered.length === 0 ? (
          <div className="text-center py-12 text-sm" style={{ color: 'var(--dim)' }}>
            No traces yet — start the stack and run load to see per-request decompositions.
          </div>
        ) : (
          filtered.map((s, i) => (
            <WaterfallRow key={i} sample={s} maxTotal={maxTotal} />
          ))
        )}
      </div>
    </div>
  )
}
