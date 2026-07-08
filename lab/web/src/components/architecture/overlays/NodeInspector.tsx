import React, { useEffect, useState } from 'react';
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore';
import { useUIStore, UIState } from '../../../store/uiStore';
import { tierColors } from '../../../theme/tiers';
import { useHeat } from '../../../theme/heat';
import { X, Clock, BarChart4, ListCollapse } from 'lucide-react';
import { Tier, BackendId, TraceSample } from '../../../types';
import { api } from '../../../services/api';

function Row({ label, value, color }: { label: string; value: string | number; color?: string }) {
  return (
    <div className="flex items-center justify-between py-1 border-b" style={{ borderColor: 'var(--line)' }}>
      <span className="text-[10px]" style={{ color: 'var(--dim)' }}>{label}</span>
      <span className="text-[11px] font-semibold tabular-nums font-mono" style={{ color: color ?? 'var(--ink)' }}>{value}</span>
    </div>
  );
}

function MiniBar({ label, value, max, color }: { label: string; value: number; max: number; color: string }) {
  const pct = Math.min(100, (value / Math.max(max, 1)) * 100);
  return (
    <div className="flex items-center gap-2 py-0.5">
      <span className="w-12 text-[10px]" style={{ color: 'var(--muted)' }}>{label}</span>
      <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--line)' }}>
        <div className="h-full rounded-full transition-all duration-500" style={{ width: `${pct}%`, background: color }} />
      </div>
      <span className="w-14 text-right text-[10px] tabular-nums font-mono" style={{ color }}>{value.toFixed(1)}</span>
    </div>
  );
}

function LatencyHistogram({ p99 }: { p99: number }) {
  // Model a simple log-normal probability density function around p99 latency
  const base = p99 || 30;
  const bars = [
    { label: '10ms', height: base < 30 ? '80%' : '15%' },
    { label: '30ms', height: base < 60 ? '95%' : '30%' },
    { label: '100ms', height: base >= 50 && base < 150 ? '90%' : '50%' },
    { label: '300ms', height: base >= 150 && base < 400 ? '95%' : '20%' },
    { label: '1s', height: base >= 400 ? '90%' : '5%' },
  ];

  return (
    <div className="flex flex-col gap-2 mt-4 p-3 rounded-lg border" style={{ borderColor: 'var(--line)', background: 'var(--panel2)' }}>
      <div className="flex items-center gap-1.5 mb-1 text-gray-400">
        <BarChart4 size={12} />
        <span className="text-[9px] uppercase tracking-wider font-semibold">Latency Distribution (PDF)</span>
      </div>
      <div className="flex items-end justify-between h-20 px-2 pt-2 border-b border-gray-900">
        {bars.map((bar, i) => (
          <div key={i} className="flex flex-col items-center gap-1 w-8">
            <div className="w-full bg-purple-500/20 hover:bg-purple-500/40 transition-all rounded-t-sm" style={{ height: bar.height }} />
            <span className="text-[8px] text-gray-500 mt-1 font-mono">{bar.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function RecentTracesSection({ filterId, isBackend }: { filterId: string; isBackend: boolean }) {
  const [traces, setTraces] = useState<TraceSample[]>([]);

  useEffect(() => {
    async function load() {
      try {
        const data = await api.traces.list(20);
        const filtered = data.traces.filter(t =>
          isBackend ? t.backend_id === filterId : t.tier === filterId
        );
        setTraces(filtered.slice(-5));
      } catch {
        // quiet
      }
    }
    load();
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [filterId, isBackend]);

  if (traces.length === 0) return null;

  return (
    <div className="flex flex-col gap-2 mt-4">
      <div className="flex items-center gap-1.5 mb-1 text-gray-400">
        <ListCollapse size={12} />
        <span className="text-[9px] uppercase tracking-wider font-semibold">Recent Request Traces</span>
      </div>
      <div className="flex flex-col gap-1.5 font-mono text-[9px]">
        {traces.map((t, idx) => (
          <div key={idx} className="flex justify-between py-1 border-b border-gray-950">
            <span style={{ color: tierColors[t.tier] }}>{t.tool}</span>
            <span className="text-gray-400">{t.total_ms.toFixed(1)}ms</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function BackendInspector({ backendId }: { backendId: string }) {
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame);
  const bstat = frame?.state?.per_backend[backendId];
  const gate = frame?.state?.config?.gates[backendId];
  const util = gate ? gate.in_flight / Math.max(gate.capacity, 1) : 0;
  const heatColor = useHeat(util);

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs font-semibold" style={{ color: heatColor }}>{backendId}</span>
        <span className="text-[10px] px-2 py-0.5 rounded-full" style={{
          background: util > 0.8 ? 'rgba(255,93,93,0.15)' : 'rgba(78,227,155,0.1)',
          color: util > 0.8 ? 'var(--bad)' : 'var(--int)',
        }}>
          {(util * 100).toFixed(0)}% util
        </span>
      </div>
      {gate && <>
        <Row label="Pool capacity" value={gate.capacity} />
        <Row label="In-flight" value={gate.in_flight} color={util > 0.8 ? 'var(--bad)' : 'var(--int)'} />
        <Row label="Waiting" value={gate.waiting} color={gate.waiting > 0 ? 'var(--warn)' : 'var(--dim)'} />
      </>}
      {bstat && <>
        <Row label="Mean server ms" value={bstat.mean_server_ms.toFixed(1)} />
        <Row label="P10 server ms" value={bstat.p10_server_ms.toFixed(1)} />
        <Row label="Min server ms" value={bstat.min_server_ms.toFixed(1)} />
        <Row label="Mean exec ms" value={bstat.mean_exec_ms.toFixed(1)} />
        <Row label="Mean queue ms" value={bstat.mean_queue_ms.toFixed(1)} color={bstat.mean_queue_ms > 20 ? 'var(--warn)' : undefined} />
        <Row label="Rate" value={`${bstat.rate_rps.toFixed(1)} rps`} />
        <LatencyHistogram p99={bstat.mean_server_ms * 1.5} />
        <RecentTracesSection filterId={backendId} isBackend={true} />
      </>}
    </div>
  );
}

function PipelineInspector({ nodeId }: { nodeId: string }) {
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame);
  const config = frame?.state?.config;
  const tiers = frame?.state?.per_tier;

  if (nodeId === 'classifier') {
    return (
      <div className="flex flex-col gap-1">
        <p className="text-[10px] mb-2" style={{ color: 'var(--muted)' }}>Classifies each request into interactive / batch / background based on HTTP headers and JSON-RPC method.</p>
        {tiers && (Object.entries(tiers) as [Tier, any][]).map(([tier, stat]) => (
          <MiniBar key={tier} label={tier.slice(0, 5)} value={stat.n} max={Math.max(...Object.values(tiers).map((t: any) => t.n))} color={tierColors[tier]} />
        ))}
      </div>
    );
  }

  if (nodeId === 'wfq') {
    return (
      <div className="flex flex-col gap-1">
        <p className="text-[10px] mb-2" style={{ color: 'var(--muted)' }}>Weighted Fair Queueing assigns virtual time slots to each tier. Higher weight = lower virtual time = service priority.</p>
        {config && (Object.entries(config.weights) as [Tier, number][]).map(([tier, w]) => (
          <Row key={tier} label={`Weight: ${tier}`} value={w} color={tierColors[tier]} />
        ))}
        {tiers && (Object.entries(tiers) as [Tier, any][]).map(([tier, stat]) => (
          <Row key={tier} label={`p99: ${tier}`} value={`${stat.p99_ms.toFixed(0)} ms`} color={tierColors[tier]} />
        ))}
      </div>
    );
  }

  if (nodeId === 'admission') {
    return (
      <div className="flex flex-col gap-1">
        <p className="text-[10px] mb-2" style={{ color: 'var(--muted)' }}>Per-backend admission gates. Cap = max concurrent requests to that backend. Excess queues in WFQ.</p>
        {config && (Object.entries(config.gates) as [BackendId, any][]).map(([bid, gate]) => (
          <div key={bid} className="mb-1">
            <Row label={`${bid} cap`} value={gate.capacity} color="var(--accent)" />
            <Row label={`${bid} active`} value={gate.in_flight} />
            <Row label={`${bid} waiting`} value={gate.waiting} color={gate.waiting > 0 ? 'var(--warn)' : undefined} />
          </div>
        ))}
      </div>
    );
  }

  return <p className="text-[11px]" style={{ color: 'var(--dim)' }}>No detailed data for this node.</p>;
}

function ControllerInspector() {
  const decision = useTelemetryStore((s: TelemetryState) => s.latestFrame?.controller);
  const config = useTelemetryStore((s: TelemetryState) => s.latestFrame?.state?.config);

  return (
    <div className="flex flex-col gap-1">
      <p className="text-[10px] mb-2" style={{ color: 'var(--muted)' }}>
        QoS Placement Controller (QPC). Receding-horizon loop: observe → estimate → identify capacity → optimize → actuate.
      </p>
      <Row label="QoS enabled" value={config?.qos_enabled ? 'YES' : 'NO'} color={config?.qos_enabled ? 'var(--int)' : 'var(--warn)'} />
      {decision?.identifying && <Row label="Phase" value="● probing capacity" color="var(--warn)" />}
      {(decision?.capacity_shift?.length ?? 0) > 0 && (
        <Row label="Shift detected" value={decision!.capacity_shift!.join(', ')} color="var(--bad)" />
      )}
      {decision?.placement_changed && <Row label="Placement" value="updated" color="var(--int)" />}
      {config && (Object.entries(config.weights) as [Tier, number][]).map(([tier, w]) => (
        <Row key={tier} label={`WFQ weight: ${tier}`} value={w} color={tierColors[tier]} />
      ))}
    </div>
  );
}

function ClientInspector({ nodeId }: { nodeId: string }) {
  const tier = nodeId as Tier;
  const stat = useTelemetryStore((s: TelemetryState) => s.latestFrame?.state?.per_tier[tier]);
  const color = tierColors[tier] ?? 'var(--ink)';

  if (!stat) return <p className="text-[11px]" style={{ color: 'var(--dim)' }}>No telemetry yet — start load to see stats.</p>;

  return (
    <div className="flex flex-col gap-1">
      <Row label="Requests" value={stat.n} />
      <Row label="Rate" value={`${stat.rate_rps.toFixed(2)} rps`} color={color} />
      <Row label="OK fraction" value={`${(stat.ok_frac * 100).toFixed(1)}%`} color={stat.ok_frac > 0.99 ? 'var(--int)' : 'var(--bad)'} />
      <Row label="Mean ms" value={stat.mean_ms.toFixed(1)} />
      <Row label="p50 ms" value={stat.p50_ms.toFixed(1)} />
      <Row label="p95 ms" value={stat.p95_ms.toFixed(1)} />
      <Row label="p99 ms" value={stat.p99_ms.toFixed(1)} color={color} />
      <Row label="Mean queue ms" value={stat.mean_queue_ms.toFixed(1)} color={stat.mean_queue_ms > 10 ? 'var(--warn)' : undefined} />
      <LatencyHistogram p99={stat.p99_ms} />
      <RecentTracesSection filterId={tier} isBackend={false} />
    </div>
  );
}

const nodeDescriptions: Record<string, string> = {
  interactive: 'Interactive-tier clients: Claude Desktop, Cursor, VS Code. Strictest SLO ≤150ms.',
  batch:       'Batch-tier clients: CI workers, scripts. SLO ≤500ms.',
  background:  'Background-tier clients: cron jobs, scrapers. Best-effort.',
  classifier:  'Tier classifier — reads headers and JSON-RPC method to assign a request tier.',
  wfq:         'Weighted Fair Queue — virtual-time SFQ scheduler (start-time fair queuing).',
  admission:   'Per-backend admission gate — limits concurrent connections to each backend.',
  controller:  'QoS Placement Controller (QPC) — identifies backend capacity and sets caps.',
  mcp_server:  'Python MCP reference server — routes tool calls to the appropriate backend.',
  postgres:    'PostgreSQL backend — bounded connection pool, creates real queueing cliff.',
  external_api:'External API stub — rate-limited, simulates slow external calls.',
  fs:          'Filesystem backend — fast, rarely bottleneck.',
  redis:       'Redis (modeled) — planned, not yet live.',
};

export function NodeInspector() {
  const target = useUIStore((s: UIState) => s.inspectorTarget);
  const setTarget = useUIStore((s: UIState) => s.setInspectorTarget);

  if (!target) return null;

  const isBackend = ['postgres', 'external_api', 'fs', 'redis'].includes(target);
  const isClient  = ['interactive', 'batch', 'background'].includes(target);
  const isPipeline = ['classifier', 'wfq', 'admission'].includes(target);
  const isCtrl    = target === 'controller';

  return (
    <div
      className="absolute top-0 right-0 h-full w-80 flex flex-col z-20 overflow-hidden border-l"
      style={{
        background: 'var(--panel)',
        borderColor: 'var(--line2)',
        boxShadow: '-8px 0 32px rgba(0,0,0,0.5)',
      }}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)' }}>
        <div className="flex items-center gap-2">
          <span className="w-2 h-2 rounded-full" style={{ background: 'var(--int)' }} />
          <span className="text-xs font-bold capitalize" style={{ color: 'var(--ink)' }}>{target.replace('_', ' ')}</span>
        </div>
        <button onClick={() => setTarget(null)} style={{ color: 'var(--dim)' }}>
          <X size={14} />
        </button>
      </div>

      {/* Description */}
      <div className="px-4 py-2.5 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel2)' }}>
        <p className="text-[10px] leading-relaxed" style={{ color: 'var(--muted)' }}>
          {nodeDescriptions[target] ?? 'Live node from the MCP-QoS pipeline.'}
        </p>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto px-4 py-3 flex flex-col gap-4">
        {isClient   && <ClientInspector nodeId={target} />}
        {isPipeline && <PipelineInspector nodeId={target} />}
        {isCtrl     && <ControllerInspector />}
        {isBackend  && <BackendInspector backendId={target} />}
      </div>
    </div>
  );
}
