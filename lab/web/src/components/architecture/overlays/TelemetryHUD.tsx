import React from 'react'
import { useTelemetryStore } from '../../../store/telemetryStore'
import { tierColors } from '../../../theme/tiers'

const SLO_MS = 150

function Spark({ data }: { data: { ts: number; val: number }[] }) {
  if (data.length < 2) return <div className="h-8 w-full" />
  const vals = data.map(d => d.val)
  const min = Math.min(...vals), max = Math.max(...vals) || 1
  const W = 80, H = 30
  const pts = vals.slice(-30).map((v, i, arr) =>
    `${(i / (arr.length - 1)) * W},${H - ((v - min) / (max - min)) * H}`
  ).join(' ')

  return (
    <svg width={W} height={H} className="block">
      <polyline
        points={pts}
        fill="none"
        stroke="var(--int)"
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  )
}

export function TelemetryHUD() {
  const frame = useTelemetryStore(s => s.latestFrame)
  const p99Series = useTelemetryStore(s => s.history.interactiveP99)
  const tputSeries = useTelemetryStore(s => s.history.throughput)

  const p99 = frame?.state?.per_tier['interactive']?.p99_ms ?? 0
  const tput = tputSeries.length ? tputSeries[tputSeries.length - 1].val : 0
  const sloOk = p99 > 0 && p99 < SLO_MS

  const tierStats = (['interactive', 'batch', 'background'] as const).map(t => ({
    tier: t,
    stat: frame?.state?.per_tier[t],
    color: tierColors[t],
  }))

  return (
    <div
      className="absolute top-3 right-3 flex flex-col gap-3 p-3 rounded-xl z-10 min-w-[180px]"
      style={{
        background: 'var(--glass)',
        backdropFilter: 'blur(12px)',
        border: '1px solid var(--line2)',
        boxShadow: '0 4px 24px rgba(0,0,0,0.4)',
      }}
    >
      {/* Interactive p99 */}
      <div>
        <div className="flex items-center justify-between mb-1">
          <span className="text-[10px] uppercase tracking-widest font-semibold" style={{ color: 'var(--dim)' }}>
            Interactive p99 · SLO ≤{SLO_MS}ms
          </span>
        </div>
        <div className="flex items-end gap-3">
          <span
            className="text-2xl font-bold tabular-nums leading-none"
            style={{ color: p99 === 0 ? 'var(--dim)' : sloOk ? 'var(--int)' : 'var(--bad)' }}
          >
            {p99 ? p99.toFixed(0) : '—'}
            <span className="text-xs font-normal ml-0.5" style={{ color: 'var(--muted)' }}>ms</span>
          </span>
          <Spark data={p99Series} />
        </div>
      </div>

      {/* Throughput */}
      <div>
        <div className="flex items-center justify-between mb-1">
          <span className="text-[10px] uppercase tracking-widest font-semibold" style={{ color: 'var(--dim)' }}>Throughput</span>
        </div>
        <div className="flex items-end gap-3">
          <span className="text-xl font-bold tabular-nums leading-none" style={{ color: 'var(--ink)' }}>
            {tput ? tput.toFixed(1) : '—'}
            <span className="text-xs font-normal ml-0.5" style={{ color: 'var(--muted)' }}>rps</span>
          </span>
          <Spark data={tputSeries} />
        </div>
      </div>

      {/* Per-tier p99 bars */}
      <div className="flex flex-col gap-1.5">
        <span className="text-[10px] uppercase tracking-widest font-semibold" style={{ color: 'var(--dim)' }}>Per-Tier p99 (ms)</span>
        {tierStats.map(({ tier, stat, color }) => (
          <div key={tier} className="flex items-center gap-2">
            <span className="w-8 text-[10px] capitalize" style={{ color: 'var(--muted)' }}>{tier.slice(0, 4)}</span>
            <div className="flex-1 h-2 rounded-full overflow-hidden" style={{ background: 'var(--line)' }}>
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${Math.min(100, ((stat?.p99_ms ?? 0) / 500) * 100)}%`,
                  background: color,
                }}
              />
            </div>
            <span className="w-10 text-right text-[10px] tabular-nums" style={{ color }}>
              {stat ? stat.p99_ms.toFixed(0) : '—'}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}
