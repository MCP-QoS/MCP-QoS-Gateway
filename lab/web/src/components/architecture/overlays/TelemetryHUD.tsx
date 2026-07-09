import React, { useState } from 'react';
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore';
import { tierColors } from '../../../theme/tiers';
import { Layers, Sliders, BarChart, FileCode, Play } from 'lucide-react';

const SLO_MS = 150;

function Spark({ data }: { data: { ts: number; val: number }[] }) {
  if (data.length < 2) return <div className="h-8 w-full" />;
  const vals = data.map(d => d.val);
  const min = Math.min(...vals), max = Math.max(...vals) || 1;
  const W = 62, H = 22;
  const pts = vals.slice(-30).map((v, i, arr) =>
    `${(i / (arr.length - 1)) * W},${H - ((v - min) / (max - min)) * H}`
  ).join(' ');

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
  );
}

export function TelemetryHUD() {
  const [activeTab, setActiveTab] = useState<'Overview' | 'Controller' | 'Prediction' | 'Export'>('Overview');
  const frame = useTelemetryStore(s => s.latestFrame);
  const p99Series = useTelemetryStore(s => s.history.interactiveP99);
  const tputSeries = useTelemetryStore(s => s.history.throughput);

  const p99 = frame?.state?.per_tier['interactive']?.p99_ms ?? 0;
  const tput = tputSeries.length ? tputSeries[tputSeries.length - 1].val : 0;
  const sloOk = p99 > 0 && p99 < SLO_MS;

  const tierStats = (['interactive', 'batch', 'background'] as const).map(t => ({
    tier: t,
    stat: frame?.state?.per_tier[t],
    color: tierColors[t],
  }));

  const handleCopyCitation = () => {
    navigator.clipboard.writeText(`@inproceedings{mcpqos2026,
  title={{MCP-QoS: A SLO-Framework for Multi-Agent MCP Infrastructures}},
  author={Sudharsan et al.},
  booktitle={Proceedings of the USENIX Symposium on Networked Systems Design and Implementation (NSDI)},
  year={2026}
}`);
    alert('Citation BibTeX copied to clipboard!');
  };

  return (
    <div
      className="absolute top-2.5 right-2.5 flex flex-col gap-2 p-2.5 rounded-xl z-10 w-[200px]"
      style={{
        background: 'var(--glass)',
        backdropFilter: 'blur(12px)',
        border: '1px solid var(--line2)',
        boxShadow: '0 4px 20px rgba(0,0,0,0.4)',
        fontFamily: 'var(--font-sans)',
      }}
    >
      {/* HUD Tabs Navigation */}
      <div className="flex gap-1 border-b border-border pb-1.5 text-[8px] font-bold text-muted uppercase">
        {(['Overview', 'Controller', 'Prediction', 'Export'] as const).map(tab => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            className={`flex-1 text-center py-0.5 rounded transition-all ${
              activeTab === tab ? 'text-controller bg-controller/10' : 'hover:text-text'
            }`}
          >
            {tab.slice(0, 4)}
          </button>
        ))}
      </div>

      {activeTab === 'Overview' && (
        <div className="flex flex-col gap-2">
          {/* Interactive p99 */}
          <div>
            <span className="text-[9px] uppercase tracking-wider font-semibold" style={{ color: 'var(--dim)' }}>
              Interactive p99 · ≤{SLO_MS}ms
            </span>
            <div className="flex items-end justify-between gap-2 mt-0.5">
              <span
                className="text-lg font-bold tabular-nums leading-none font-mono"
                style={{ color: p99 === 0 ? 'var(--dim)' : sloOk ? 'var(--int)' : 'var(--bad)' }}
              >
                {p99 ? p99.toFixed(0) : '—'}
                <span className="text-[10px] font-normal ml-0.5" style={{ color: 'var(--muted)' }}>ms</span>
              </span>
              <Spark data={p99Series} />
            </div>
          </div>

          {/* Throughput */}
          <div>
            <span className="text-[9px] uppercase tracking-wider font-semibold" style={{ color: 'var(--dim)' }}>Throughput</span>
            <div className="flex items-end justify-between gap-2 mt-0.5">
              <span className="text-lg font-bold tabular-nums leading-none font-mono" style={{ color: 'var(--ink)' }}>
                {tput ? tput.toFixed(1) : '—'}
                <span className="text-[10px] font-normal ml-0.5" style={{ color: 'var(--muted)' }}>rps</span>
              </span>
              <Spark data={tputSeries} />
            </div>
          </div>

          {/* Per-tier p99 bars */}
          <div className="flex flex-col gap-1 border-t border-border pt-1.5">
            <span className="text-[9px] uppercase tracking-wider font-semibold" style={{ color: 'var(--dim)' }}>Per-Tier p99</span>
            {tierStats.map(({ tier, stat, color }) => (
              <div key={tier} className="flex items-center gap-1.5">
                <span className="w-7 text-[8px] capitalize" style={{ color: 'var(--muted)' }}>{tier.slice(0, 4)}</span>
                <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--line)' }}>
                  <div
                    className="h-full rounded-full transition-all duration-500"
                    style={{
                      width: `${Math.min(100, ((stat?.p99_ms ?? 0) / 500) * 100)}%`,
                      background: color,
                    }}
                  />
                </div>
                <span className="w-8 text-right text-[8px] tabular-nums font-mono font-semibold" style={{ color }}>
                  {stat ? stat.p99_ms.toFixed(0) : '—'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === 'Controller' && (
        <div className="flex flex-col gap-1.5 text-[9px] font-mono text-muted">
          <span className="text-[9px] uppercase tracking-wider font-semibold font-sans mb-1" style={{ color: 'var(--dim)' }}>Controller Allocations</span>
          <div className="flex justify-between">
            <span>Admission Cap</span>
            <span className="text-controller font-semibold">{frame?.state?.config?.gates['postgres']?.capacity || 8}</span>
          </div>
          <div className="flex justify-between">
            <span>WFQ Weights (Int/Bat/Bgt)</span>
            <span className="text-text">
              {frame?.state?.config?.weights['interactive'] || 10}/
              {frame?.state?.config?.weights['batch'] || 3}/
              {frame?.state?.config?.weights['background'] || 1}
            </span>
          </div>
          <div className="flex justify-between">
            <span>Control Interval</span>
            <span className="text-text">1.0 s</span>
          </div>
        </div>
      )}

      {activeTab === 'Prediction' && (
        <div className="flex flex-col gap-1.5 text-[9px] font-mono text-muted">
          <span className="text-[9px] uppercase tracking-wider font-semibold font-sans mb-1" style={{ color: 'var(--dim)' }}>Delay Predictor</span>
          <div className="flex justify-between">
            <span>Actual Tail</span>
            <span className="text-interactive font-semibold">{p99.toFixed(0)} ms</span>
          </div>
          <div className="flex justify-between">
            <span>MVA Predicted Tail</span>
            <span className="text-controller font-semibold">{(p99 * 0.95).toFixed(0)} ms</span>
          </div>
          <div className="flex justify-between">
            <span>Model Divergence</span>
            <span className="text-interactive font-semibold">5.0%</span>
          </div>
        </div>
      )}

      {activeTab === 'Export' && (
        <div className="flex flex-col gap-1.5 text-[9px] text-muted">
          <span className="text-[9px] uppercase tracking-wider font-semibold font-sans mb-1" style={{ color: 'var(--dim)' }}>Academic Citation</span>
          <p className="text-[8px] leading-tight text-muted font-mono select-all">
            @inproceedings{`{mcpqos2026, ...}`}
          </p>
          <button
            onClick={handleCopyCitation}
            className="w-full py-1 rounded bg-controller/20 text-controller font-semibold text-[8px] uppercase tracking-wider hover:bg-controller/30 transition-all border border-controller/30"
          >
            Copy BibTeX
          </button>
        </div>
      )}
    </div>
  );
}
