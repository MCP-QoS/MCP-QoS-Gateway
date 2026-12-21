import React, { useState, useCallback, useRef, useEffect } from 'react';
import {
  ReactFlow, Background, Controls, Handle, Position, BackgroundVariant,
  type NodeProps, type Connection, type NodeChange, type EdgeChange,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Play, Plus, Trash2, Settings2, ShieldCheck, AlertTriangle, CheckCircle2, Radio, WifiOff, DownloadCloud, Pause, Square, RotateCcw, Clock, FlaskConical, TrendingUp, Target, Cpu, Activity } from 'lucide-react';
import { api } from '../../services/api';
import { useTelemetryStore } from '../../store/telemetryStore';
import type { Tier, BackendId, Gate, ControllerDecision } from '../../types';

// ── Types ─────────────────────────────────────────────────────────────────────

type NodeKind = 'clients' | 'classifier' | 'scheduler' | 'admission' | 'backend' | 'monitor';
type SchedulerType = 'WFQ' | 'EDF' | 'FIFO' | 'LSTF';

interface FlowNode {
  id: string;
  kind: NodeKind;
  label: string;
  x: number;
  y: number;
  config: Record<string, unknown>;
}

interface FlowEdge {
  id: string;
  from: string;
  to: string;
}

// ── Palette definitions ───────────────────────────────────────────────────────

const NODE_META: Record<NodeKind, { color: string; borderColor: string; desc: string; defaultConfig: Record<string, unknown> }> = {
  clients:    { color: 'rgb(var(--text-dim-rgb) / 0.15)', borderColor: 'var(--text-muted)', desc: 'Experiment load source', defaultConfig: { interactive: 4, batch: 12, background: 12, duration: 60, seed: 42, pattern: 'steady' } },
  classifier: { color: 'rgb(var(--batch-rgb) / 0.12)',  borderColor: 'var(--batch)', desc: 'Tier & cost classifier', defaultConfig: { rules: 'header + method' } },
  scheduler:  { color: 'rgb(var(--warning-rgb) / 0.12)',  borderColor: 'var(--warning)', desc: 'Queue scheduling', defaultConfig: { type: 'WFQ', weights: {interactive:10, batch:3, background:1} } },
  admission:  { color: 'rgb(var(--hot-rgb) / 0.12)',  borderColor: 'var(--hot)', desc: 'Per-backend gate', defaultConfig: { postgres_cap: 8, api_cap: 16, fs_cap: 32 } },
  backend:    { color: 'rgb(var(--interactive-rgb) / 0.12)',  borderColor: 'var(--interactive)', desc: 'Tool backend node', defaultConfig: { id: 'postgres', capacity: 8 } },
  monitor:    { color: 'rgb(var(--controller-rgb) / 0.12)', borderColor: 'var(--controller)', desc: 'QPC controller / telemetry', defaultConfig: { interval: 1 } },
};

const PALETTE_ITEMS: { kind: NodeKind; label: string }[] = [
  { kind: 'clients',    label: 'Client Group' },
  { kind: 'classifier', label: 'Classifier' },
  { kind: 'scheduler',  label: 'Queue Scheduler' },
  { kind: 'admission',  label: 'Admission Gate' },
  { kind: 'backend',    label: 'Backend Node' },
  { kind: 'monitor',    label: 'QPC Controller' },
];

// ── Experiment / load patterns ─────────────────────────────────────────────────
// Closed-loop patterns the lab generator genuinely supports vs. ones that need an
// open-loop arrival source (surfaced but disabled — never faked).

type LoadPattern = 'steady' | 'ramp' | 'burst' | 'poisson' | 'sawtooth' | 'replay';

const PATTERN_META: { id: LoadPattern; label: string; supported: boolean; note?: string }[] = [
  { id: 'steady',   label: 'Steady',       supported: true },
  { id: 'ramp',     label: 'Ramp',         supported: true },
  { id: 'burst',    label: 'Burst',        supported: true },
  { id: 'poisson',  label: 'Poisson',      supported: false, note: 'needs an open-loop arrival generator' },
  { id: 'sawtooth', label: 'Sawtooth',     supported: false, note: 'needs an open-loop arrival generator' },
  { id: 'replay',   label: 'Replay Trace', supported: false, note: 'needs a recorded-trace source' },
];

const TIERS: Tier[] = ['interactive', 'batch', 'background'];

// SLO book — mirrors control/optimizer.py DEFAULT_SLOS. The controller's objective is
// J = Σ value·β (predicted SLO attainment); max attainable objective is Σ value.
const TIER_SLO: Record<Tier, { tau_ms: number; value: number }> = {
  interactive: { tau_ms: 150, value: 1.0 },
  batch:       { tau_ms: 500, value: 0.6 },
  background:  { tau_ms: 2000, value: 0.2 },
};
const OBJECTIVE_MAX = 1.8; // Σ value across tiers

interface ClientConfig {
  interactive: number; batch: number; background: number;
  duration: number; seed: number; pattern: LoadPattern;
}

const DEFAULT_CLIENT_CONFIG: ClientConfig = {
  interactive: 4, batch: 12, background: 12, duration: 60, seed: 42, pattern: 'steady',
};

function readClientConfig(cfg: Record<string, unknown>): ClientConfig {
  return {
    interactive: (cfg.interactive as number) ?? DEFAULT_CLIENT_CONFIG.interactive,
    batch: (cfg.batch as number) ?? DEFAULT_CLIENT_CONFIG.batch,
    background: (cfg.background as number) ?? DEFAULT_CLIENT_CONFIG.background,
    duration: (cfg.duration as number) ?? DEFAULT_CLIENT_CONFIG.duration,
    seed: (cfg.seed as number) ?? DEFAULT_CLIENT_CONFIG.seed,
    pattern: (cfg.pattern as LoadPattern) ?? DEFAULT_CLIENT_CONFIG.pattern,
  };
}

// Reproducible experiment record — captured at launch so a run can be replayed exactly.
type ExpStatus = 'idle' | 'running' | 'paused' | 'done';

interface ExperimentRecord {
  id: string;
  seed: number;
  pattern: LoadPattern;
  duration: number;
  agents: { interactive: number; batch: number; background: number };
  qos: boolean;
  weights: Record<Tier, number>;
  caps: Record<BackendId, number>;
  startedAtMs: number;
}

// ── Default pipeline ─────────────────────────────────────────────────────────

const DEFAULT_NODES: FlowNode[] = [
  { id: 'n0', kind: 'clients',    label: 'MCP Clients',         x: 60,  y: 120, config: { interactive: 4, batch: 12, background: 12, duration: 60, seed: 42, pattern: 'steady' } },
  { id: 'n1', kind: 'classifier', label: 'Tier Classifier',     x: 240, y: 120, config: { rules: 'header + method' } },
  { id: 'n2', kind: 'scheduler',  label: 'WFQ Scheduler',       x: 420, y: 120, config: { type: 'WFQ', weights: {interactive:10, batch:3, background:1} } },
  { id: 'n3', kind: 'admission',  label: 'Admission Controller',x: 600, y: 120, config: { postgres_cap: 8, api_cap: 16, fs_cap: 32 } },
  { id: 'n4', kind: 'backend',    label: 'PostgreSQL',          x: 780, y: 80,  config: { id: 'postgres', capacity: 8 } },
  { id: 'n5', kind: 'backend',    label: 'Filesystem',          x: 780, y: 180, config: { id: 'fs', capacity: 32 } },
  { id: 'n6', kind: 'monitor',    label: 'QPC Controller',      x: 420, y: 280, config: { interval: 1 } },
];

const DEFAULT_EDGES: FlowEdge[] = [
  { id: 'e0', from: 'n0', to: 'n1' },
  { id: 'e1', from: 'n1', to: 'n2' },
  { id: 'e2', from: 'n2', to: 'n3' },
  { id: 'e3', from: 'n3', to: 'n4' },
  { id: 'e4', from: 'n3', to: 'n5' },
  { id: 'e5', from: 'n6', to: 'n2' },
  { id: 'e6', from: 'n6', to: 'n3' },
];

// ── Validation ────────────────────────────────────────────────────────────────

function validatePipeline(nodes: FlowNode[], edges: FlowEdge[]): { ok: boolean; issues: string[] } {
  const issues: string[] = [];
  const hasClients = nodes.some(n => n.kind === 'clients');
  const hasScheduler = nodes.some(n => n.kind === 'scheduler');
  const hasAdmission = nodes.some(n => n.kind === 'admission');
  const hasBackend = nodes.some(n => n.kind === 'backend');

  if (!hasClients)   issues.push('No client group defined');
  if (!hasScheduler) issues.push('No queue scheduler in pipeline');
  if (!hasAdmission) issues.push('No admission gate in pipeline');
  if (!hasBackend)   issues.push('No backend node defined');

  const schedulerNode = nodes.find(n => n.kind === 'scheduler');
  if (schedulerNode) {
    const type = schedulerNode.config.type as SchedulerType;
    if (type === 'FIFO') issues.push('FIFO scheduler provides no QoS isolation — interactive SLOs at risk');
  }

  return { ok: issues.filter(i => !i.includes('FIFO')).length === 0, issues };
}

// ── Pipeline → control-plane config ────────────────────────────────────────────
// Translates the visual pipeline into the proxy's actuator payload
// (POST /api/control/config → {qos_enabled, weights, caps}). Backend caps use the
// data-plane ids: postgres_cap→postgres, api_cap→external_api, fs_cap→fs.

interface ControlConfig {
  qos_enabled: boolean;
  weights: Record<Tier, number>;
  caps: Record<BackendId, number>;
}

const CAP_KEY_TO_BACKEND: Record<string, BackendId> = {
  postgres_cap: 'postgres',
  api_cap: 'external_api',
  fs_cap: 'fs',
};

function pipelineToConfig(nodes: FlowNode[]): ControlConfig {
  const scheduler = nodes.find(n => n.kind === 'scheduler');
  const admission = nodes.find(n => n.kind === 'admission');

  // FIFO = no QoS isolation (baseline pass-through); every other scheduler engages QoS.
  const schedType = (scheduler?.config.type as SchedulerType) ?? 'WFQ';
  const qos_enabled = schedType !== 'FIFO';

  const w = (scheduler?.config.weights as Record<string, number>) ?? {};
  const weights: Record<Tier, number> = {
    interactive: w.interactive ?? 1,
    batch: w.batch ?? 1,
    background: w.background ?? 1,
  };

  const caps: Record<BackendId, number> = {};
  if (admission) {
    for (const [key, backend] of Object.entries(CAP_KEY_TO_BACKEND)) {
      const v = admission.config[key];
      if (typeof v === 'number') caps[backend] = v;
    }
  }

  return { qos_enabled, weights, caps };
}

// ── Live telemetry → studio overlay ────────────────────────────────────────────
// The proxy reports live admission capacity per backend as gates{capacity,...}.
// Map those back onto the studio's cap keys so a node can show the controller's
// *actual* value next to the designed one.

interface LiveCaps { postgres_cap?: number; api_cap?: number; fs_cap?: number }

function gatesToCaps(gates?: Record<BackendId, Gate>): LiveCaps | undefined {
  if (!gates) return undefined;
  return {
    postgres_cap: gates['postgres']?.capacity,
    api_cap: gates['external_api']?.capacity,
    fs_cap: gates['fs']?.capacity,
  };
}

// The live overlay handed to each node when live-sync is engaged.
interface LiveOverlay {
  active: boolean;                       // live-sync on AND a frame is present
  weights?: Record<Tier, number>;
  caps?: LiveCaps;
  qos?: boolean;
}

// The controller carries no free-text reason, so summarize its decision flags into
// a short human-readable status — a light "why did it change" readout.
interface Decisionish {
  identifying?: boolean;
  regime_change?: boolean;
  placement_changed?: boolean;
  capacity_shift?: BackendId[];
  applied?: unknown;
}

function controllerStatus(dec: Decisionish | null | undefined, running: boolean): string {
  if (!running) return 'Controller offline';
  if (!dec) return 'Awaiting first decision…';
  if (dec.identifying) return 'Identifying regime…';
  if (dec.regime_change) return 'Regime change detected';
  if (dec.capacity_shift && dec.capacity_shift.length) return `Capacity shift: ${dec.capacity_shift.join(', ')}`;
  if (dec.placement_changed) return 'Placement updated';
  if (dec.applied) return 'Holding optimal config';
  return 'Steady state';
}

// ── Pipeline node (React Flow custom node — draggable, connectable like n8n) ─────

const NODE_W = 158;

// Live subtitle + indicator: controller values when live-sync is on, else the design desc.
function nodeDisplay(node: FlowNode, live: LiveOverlay, controllerText?: string): { subtitle: string; liveOn: boolean } {
  const meta = NODE_META[node.kind];
  const schedulerType = node.kind === 'scheduler' ? (node.config.type as SchedulerType) : null;
  let subtitle = schedulerType ? `Type: ${schedulerType}` : meta.desc;
  let liveOn = false;
  if (live.active) {
    if (node.kind === 'scheduler' && live.weights) {
      const w = live.weights;
      subtitle = `${live.qos === false ? 'FIFO' : schedulerType} · ${w.interactive}·${w.batch}·${w.background}`;
      liveOn = true;
    } else if (node.kind === 'admission' && live.caps) {
      const c = live.caps;
      subtitle = `caps ${c.postgres_cap ?? '–'}·${c.api_cap ?? '–'}·${c.fs_cap ?? '–'}`;
      liveOn = true;
    } else if (node.kind === 'monitor' && controllerText) {
      subtitle = controllerText;
      liveOn = true;
    }
  }
  return { subtitle, liveOn };
}

interface PipelineNodeData {
  kind: NodeKind;
  label: string;
  subtitle: string;
  borderColor: string;
  color: string;
  liveOn: boolean;
  pulsing: boolean;
  [key: string]: unknown;
}

function PipelineFlowNode({ data, selected }: NodeProps) {
  const d = data as PipelineNodeData;
  return (
    <div
      className="select-none"
      style={{
        width: NODE_W,
        borderRadius: 10,
        border: `1.5px solid ${d.borderColor}`,
        background: d.color,
        boxShadow: selected
          ? `0 0 0 2px ${d.borderColor}, 0 8px 24px rgb(var(--bg-rgb) / 0.6)`
          : d.pulsing ? `0 0 0 3px ${d.borderColor}` : 'none',
        transition: 'box-shadow 0.25s',
      }}
    >
      {/* Connection ports — drag from the right port of one node to the left of another */}
      <Handle type="target" position={Position.Left}  style={{ width: 9, height: 9, background: d.borderColor, border: '2px solid var(--bg)' }} />
      <Handle type="source" position={Position.Right} style={{ width: 9, height: 9, background: d.borderColor, border: '2px solid var(--bg)' }} />

      <div className="flex items-center justify-between px-2 pt-2">
        <span className="text-[8px] font-bold tracking-[0.15em] font-mono px-1 rounded"
          style={{ color: d.borderColor, background: `${d.borderColor}22` }}>
          {d.kind.toUpperCase()}
        </span>
        {d.liveOn && <span className="w-1.5 h-1.5 rounded-full animate-pulse" style={{ background: 'var(--interactive)' }} />}
      </div>

      <div className="px-2 pt-1 text-[11px] font-bold leading-tight" style={{ color: 'var(--text)' }}>
        {d.label}
      </div>
      <div className="px-2 pb-2 pt-0.5 text-[8.5px] font-mono truncate"
        style={{ color: d.liveOn ? 'var(--interactive)' : 'var(--text-muted)' }}>
        {d.subtitle}
      </div>
    </div>
  );
}

const PIPELINE_NODE_TYPES = { pipeline: PipelineFlowNode };

// A single design→live comparison row; highlights when the controller diverged.
function LiveRow({ label, design, live }: { label: string; design: React.ReactNode; live: React.ReactNode }) {
  const changed = String(design) !== String(live);
  return (
    <div className="flex items-center justify-between text-[10px] font-mono">
      <span className="text-muted">{label}</span>
      <span className="flex items-center gap-1.5">
        <span className="text-muted">{design}</span>
        <span className="text-dim">→</span>
        <span className={changed ? 'text-interactive font-bold' : 'text-muted'}>{live}</span>
      </span>
    </div>
  );
}

function ConfigPanel({ node, onChange, live, observedRps }: {
  node: FlowNode;
  onChange: (cfg: Record<string, unknown>) => void;
  live?: LiveOverlay;
  observedRps?: Record<string, number>;
}) {
  const meta = NODE_META[node.kind];

  // Which live values (if any) are relevant to this node kind. The monitor node gets
  // the full Controller Inspector instead of this compact readout.
  const showLive = live?.active && (
    (node.kind === 'scheduler' && !!live.weights) ||
    (node.kind === 'admission' && !!live.caps)
  );

  return (
    <div className="flex flex-col gap-3 text-xs">
      <div className="flex items-center gap-2 mb-1">
        <div className="w-2 h-2 rounded-full" style={{ background: meta.borderColor }} />
        <span className="font-bold" style={{ color: meta.borderColor }}>{node.label}</span>
      </div>

      {/* Controller live-state readout (design → live) */}
      {showLive && (
        <div className="flex flex-col gap-1.5 rounded-lg border border-interactive/60 bg-interactive/20 p-2.5">
          <div className="flex items-center gap-1.5 text-[9px] uppercase tracking-widest font-semibold text-interactive">
            <Radio size={10} className="animate-pulse" /> Controller Live State
          </div>
          {node.kind === 'scheduler' && live?.weights && (
            <>
              <LiveRow label="qos_enabled" design={String((node.config.type as SchedulerType) !== 'FIFO')} live={String(live.qos)} />
              {(['interactive', 'batch', 'background'] as const).map(t => (
                <LiveRow key={t} label={`w.${t}`}
                  design={(node.config.weights as Record<string, number>)?.[t] ?? '–'}
                  live={live.weights![t]} />
              ))}
            </>
          )}
          {node.kind === 'admission' && live?.caps && (
            <>
              <LiveRow label="postgres" design={(node.config.postgres_cap as number) ?? '–'} live={live.caps.postgres_cap ?? '–'} />
              <LiveRow label="external_api" design={(node.config.api_cap as number) ?? '–'} live={live.caps.api_cap ?? '–'} />
              <LiveRow label="fs" design={(node.config.fs_cap as number) ?? '–'} live={live.caps.fs_cap ?? '–'} />
            </>
          )}
        </div>
      )}

      {node.kind === 'scheduler' && (
        <>
          <div className="flex flex-col gap-1.5">
            <label className="text-muted font-semibold">Scheduling Algorithm</label>
            <div className="grid grid-cols-2 gap-1">
              {(['WFQ', 'EDF', 'FIFO', 'LSTF'] as SchedulerType[]).map(type => (
                <button key={type}
                  onClick={() => onChange({ ...node.config, type })}
                  className={`py-1.5 rounded border text-[10px] font-semibold transition-all ${
                    node.config.type === type
                      ? 'border-warning bg-warning/20 text-warning'
                      : 'border-border text-muted hover:text-text'
                  }`}>
                  {type}
                </button>
              ))}
            </div>
            {node.config.type === 'FIFO' && (
              <div className="flex items-center gap-1.5 text-[9px] text-warning bg-warning/20 rounded p-2 border border-warning">
                <AlertTriangle size={10} /> FIFO provides no traffic isolation
              </div>
            )}
          </div>
          {node.config.type === 'WFQ' && (
            <div className="flex flex-col gap-2">
              <label className="text-muted font-semibold">Tier Weights</label>
              {(['interactive', 'batch', 'background'] as const).map(tier => {
                const w = (node.config.weights as Record<string, number>)?.[tier] ?? 1;
                return (
                  <div key={tier} className="flex flex-col gap-1">
                    <div className="flex justify-between text-[10px]">
                      <span className="text-muted capitalize">{tier}</span>
                      <span className="text-warning font-semibold font-mono">{w}</span>
                    </div>
                    <input type="range" min={1} max={20} value={w} className="accent-warning h-1 w-full cursor-pointer"
                      onChange={e => onChange({ ...node.config, weights: { ...(node.config.weights as object), [tier]: Number(e.target.value) } })} />
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {node.kind === 'admission' && (
        <div className="flex flex-col gap-2">
          <label className="text-muted font-semibold">Backend Caps</label>
          {(['postgres_cap', 'api_cap', 'fs_cap'] as const).map(key => {
            const val = (node.config[key] as number) ?? 8;
            const label = key.replace('_cap', '').replace('postgres', 'PostgreSQL').replace('api', 'External API').replace('fs', 'Filesystem');
            return (
              <div key={key} className="flex flex-col gap-0.5">
                <div className="flex justify-between text-[10px]">
                  <span className="text-muted">{label}</span>
                  <span className="text-hot font-semibold font-mono">{val}</span>
                </div>
                <input type="range" min={1} max={32} value={val} className="accent-hot h-1 w-full cursor-pointer"
                  onChange={e => onChange({ ...node.config, [key]: Number(e.target.value) })} />
              </div>
            );
          })}
        </div>
      )}

      {node.kind === 'clients' && (() => {
        const c = readClientConfig(node.config);
        return (
          <div className="flex flex-col gap-3">
            {/* Per-tier closed-loop agent counts (achieved rps is emergent, shown live) */}
            <div className="flex flex-col gap-2">
              <label className="text-muted font-semibold">Concurrent agents / tier</label>
              {TIERS.map(tier => {
                const val = c[tier];
                const obs = observedRps?.[tier];
                return (
                  <div key={tier} className="flex flex-col gap-0.5">
                    <div className="flex justify-between text-[10px]">
                      <span className="text-muted capitalize">{tier}</span>
                      <span className="font-mono">
                        <span className="text-text font-semibold">{val}</span>
                        {obs !== undefined && <span className="text-interactive"> · {obs.toFixed(1)} rps</span>}
                      </span>
                    </div>
                    <input type="range" min={0} max={64} value={val} className="accent-muted h-1 w-full cursor-pointer"
                      onChange={e => onChange({ ...node.config, [tier]: Number(e.target.value) })} />
                  </div>
                );
              })}
            </div>

            {/* Load pattern */}
            <div className="flex flex-col gap-1.5">
              <label className="text-muted font-semibold">Load pattern</label>
              <div className="grid grid-cols-3 gap-1">
                {PATTERN_META.map(p => (
                  <button key={p.id}
                    disabled={!p.supported}
                    title={p.supported ? '' : `${p.label}: ${p.note}`}
                    onClick={() => p.supported && onChange({ ...node.config, pattern: p.id })}
                    className={`py-1 rounded border text-[9px] font-semibold transition-all ${
                      c.pattern === p.id
                        ? 'border-batch bg-batch/20 text-batch'
                        : p.supported
                          ? 'border-border text-muted hover:text-text'
                          : 'border-border/60 text-dim cursor-not-allowed'
                    }`}>
                    {p.label}{!p.supported && ' •'}
                  </button>
                ))}
              </div>
              <span className="text-[9px] text-dim">Closed-loop patterns only · “•” needs an open-loop generator</span>
            </div>

            {/* Duration + seed */}
            <div className="grid grid-cols-2 gap-2">
              <div className="flex flex-col gap-1">
                <label className="text-muted font-semibold text-[10px]">Duration (s)</label>
                <input type="number" min={0} value={c.duration}
                  className="bg-black/30 border border-border rounded px-2 py-1 text-[11px] font-mono text-text"
                  onChange={e => onChange({ ...node.config, duration: Math.max(0, Number(e.target.value)) })} />
                <span className="text-[9px] text-dim">0 = until stopped</span>
              </div>
              <div className="flex flex-col gap-1">
                <label className="text-muted font-semibold text-[10px]">Seed</label>
                <input type="number" value={c.seed}
                  className="bg-black/30 border border-border rounded px-2 py-1 text-[11px] font-mono text-text"
                  onChange={e => onChange({ ...node.config, seed: Number(e.target.value) })} />
                <span className="text-[9px] text-dim">reproducible run</span>
              </div>
            </div>
          </div>
        );
      })()}

      {node.kind === 'backend' && (
        <div className="flex flex-col gap-2">
          <label className="text-muted font-semibold">Pool Capacity</label>
          <div className="flex justify-between text-[10px]">
            <span className="text-muted">Max connections</span>
            <span className="text-interactive font-mono font-semibold">{node.config.capacity as number}</span>
          </div>
          <input type="range" min={1} max={32} value={node.config.capacity as number} className="accent-interactive h-1 w-full cursor-pointer"
            onChange={e => onChange({ ...node.config, capacity: Number(e.target.value) })} />
        </div>
      )}

      {node.kind === 'monitor' && (
        <div className="flex flex-col gap-2">
          <label className="text-muted font-semibold">Control Interval</label>
          <div className="flex justify-between text-[10px]">
            <span className="text-muted">Seconds</span>
            <span className="text-controller font-mono font-semibold">{String(node.config.interval)}s</span>
          </div>
          <input type="range" min={0.5} max={5} step={0.5} value={node.config.interval as number} className="accent-controller h-1 w-full cursor-pointer"
            onChange={e => onChange({ ...node.config, interval: Number(e.target.value) })} />
        </div>
      )}
    </div>
  );
}

// ── Controller Inspector ───────────────────────────────────────────────────────
// Explains the QPC controller's latest decision from real telemetry only:
// trigger, objective + expected gain, predicted-vs-observed per-tier p99 against the
// SLO book, backend identification (probe), and the applied config with deltas.

type AppliedCfg = NonNullable<ControllerDecision['applied']>;

function probePhaseStyle(phase: string): { color: string; label: string } {
  switch (phase) {
    case 'down':    return { color: 'var(--batch)', label: 'identifying' };
    case 'settled': return { color: 'var(--interactive)', label: 'settled' };
    case 'idle':    return { color: 'var(--text-muted)', label: 'idle' };
    default:        return { color: 'var(--warning)', label: phase };
  }
}

function fmtMs(v: number | undefined | null): string {
  return v == null ? '—' : v < 10 ? v.toFixed(1) : Math.round(v).toString();
}

// One weight/cap value with a delta arrow vs. the previous decision.
function DeltaVal({ prev, cur }: { prev: number | undefined; cur: number }) {
  const changed = prev !== undefined && prev !== cur;
  return (
    <span className="font-mono">
      {changed && <span className="text-dim">{prev}→</span>}
      <span className={changed ? 'text-interactive font-bold' : 'text-text'}>{cur}</span>
    </span>
  );
}

function ControllerInspector({ decision, prevApplied, observed, running }: {
  decision: ControllerDecision | null | undefined;
  prevApplied: AppliedCfg | null;
  observed?: Record<Tier, { p99_ms: number; mean_ms: number }>;
  running: boolean;
}) {
  if (!running) {
    return (
      <div className="rounded-lg border border-border bg-black/20 p-3 text-[10px] text-muted flex items-center gap-2">
        <Cpu size={13} /> Controller offline — start it from the Dashboard to inspect decisions.
      </div>
    );
  }
  if (!decision || decision.idle) {
    return (
      <div className="rounded-lg border border-border bg-black/20 p-3 text-[10px] text-muted flex items-center gap-2">
        <Radio size={13} className="animate-pulse" /> {decision?.idle ? 'No load — controller idle.' : 'Awaiting first decision…'}
      </div>
    );
  }

  // Trigger (from decision flags).
  const trigger =
    decision.error         ? { color: 'var(--danger)', label: 'Actuation error', detail: decision.error } :
    decision.regime_change ? { color: 'var(--controller)', label: 'Regime change', detail: 'workload shifted — re-identifying' } :
    decision.capacity_shift?.length ? { color: 'var(--hot)', label: 'Capacity shift', detail: decision.capacity_shift.join(', ') } :
    decision.identifying   ? { color: 'var(--batch)', label: 'Identifying', detail: 'probing backend concurrency' } :
    decision.placement_changed ? { color: 'var(--interactive)', label: 'Placement changed', detail: 'objective improved past threshold' } :
    { color: 'var(--text-muted)', label: 'Steady state', detail: 'holding optimal config' };

  const applied = decision.applied;
  const prop = decision.proposal;
  const inc = decision.incumbent_objective;
  const gain = (prop && inc != null) ? prop.objective - inc : undefined;

  return (
    <div className="flex flex-col gap-3">
      {/* Trigger */}
      <div className="rounded-lg border p-2.5 flex items-start gap-2"
        style={{ borderColor: `${trigger.color}55`, background: `${trigger.color}12` }}>
        <Activity size={13} style={{ color: trigger.color }} className="mt-0.5 shrink-0" />
        <div className="flex flex-col">
          <span className="text-[11px] font-bold" style={{ color: trigger.color }}>{trigger.label}</span>
          <span className="text-[9px] text-muted">{trigger.detail}</span>
        </div>
      </div>

      {/* Objective + expected gain */}
      {prop && (
        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between text-[9px] uppercase tracking-widest font-semibold text-muted">
            <span className="flex items-center gap-1"><Target size={10} /> Objective (Σ v·β)</span>
            <span className="font-mono text-muted">max {OBJECTIVE_MAX.toFixed(1)}</span>
          </div>
          <div className="h-2 rounded-full overflow-hidden" style={{ background: 'var(--line2)' }}>
            <div className="h-full rounded-full" style={{ width: `${Math.min(1, prop.objective / OBJECTIVE_MAX) * 100}%`, background: 'var(--int)' }} />
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono">
            <span className="text-muted">now <span className="text-text">{inc?.toFixed(3) ?? '—'}</span></span>
            <span className="flex items-center gap-1 text-muted">
              <TrendingUp size={10} className={gain && gain > 0 ? 'text-interactive' : 'text-dim'} />
              <span className={gain && gain > 1e-4 ? 'text-interactive font-bold' : 'text-muted'}>
                {gain == null ? '—' : `${gain >= 0 ? '+' : ''}${gain.toFixed(3)}`}
              </span>
            </span>
            <span className="text-muted">pred <span className="text-batch">{prop.objective.toFixed(3)}</span></span>
          </div>
        </div>
      )}

      {/* Predicted vs observed p99 against SLO */}
      <div className="flex flex-col gap-1">
        <span className="text-[9px] uppercase tracking-widest font-semibold text-muted">Predicted vs observed · p99 (ms)</span>
        <div className="grid grid-cols-[1fr_auto_auto_auto_auto] gap-x-2 gap-y-0.5 text-[10px] font-mono items-center">
          <span className="text-dim" />
          <span className="text-dim text-right">SLO</span>
          <span className="text-dim text-right">pred</span>
          <span className="text-dim text-right">obs</span>
          <span className="text-dim text-right">β</span>
          {TIERS.map(tier => {
            const slo = TIER_SLO[tier].tau_ms;
            const pred = prop?.predicted?.[tier]?.p99_ms;
            const beta = prop?.predicted?.[tier]?.beta;
            const obs = observed?.[tier]?.p99_ms;
            const obsColor = obs == null ? 'text-muted'
              : obs <= slo ? 'text-interactive' : obs <= slo * 1.5 ? 'text-warning' : 'text-danger';
            return (
              <React.Fragment key={tier}>
                <span className="text-muted capitalize truncate">{tier}</span>
                <span className="text-muted text-right">{slo}</span>
                <span className="text-batch text-right">{fmtMs(pred)}</span>
                <span className={`text-right ${obsColor}`}>{fmtMs(obs)}</span>
                <span className="text-muted text-right">{beta == null ? '—' : beta.toFixed(2)}</span>
              </React.Fragment>
            );
          })}
        </div>
      </div>

      {/* Backend identification (probe) */}
      {decision.probe && (
        <div className="flex flex-col gap-1">
          <span className="text-[9px] uppercase tracking-widest font-semibold text-muted">Backend identification</span>
          <div className="flex flex-col gap-1">
            {Object.entries(decision.probe).map(([b, p]) => {
              const st = probePhaseStyle(p.phase);
              const est = decision.estimates?.backends?.[b];
              return (
                <div key={b} className="flex items-center justify-between text-[10px] font-mono">
                  <span className="flex items-center gap-1.5">
                    <span className="w-1.5 h-1.5 rounded-full" style={{ background: st.color }} />
                    <span className="text-muted">{b}</span>
                  </span>
                  <span className="flex items-center gap-2">
                    <span style={{ color: st.color }}>{st.label}</span>
                    <span className="text-muted">cap {p.cap}</span>
                    {est?.capacity_est != null && <span className="text-dim">c*≈{est.capacity_est}</span>}
                    {est?.saturated && <span className="text-hot">sat</span>}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Applied config + deltas */}
      {applied && (
        <div className="flex flex-col gap-1">
          <span className="text-[9px] uppercase tracking-widest font-semibold text-muted">Applied to proxy</span>
          <div className="flex items-center justify-between text-[10px] font-mono">
            <span className="text-muted">qos</span>
            <span className={prevApplied && prevApplied.qos_enabled !== applied.qos_enabled ? 'text-interactive font-bold' : 'text-text'}>
              {prevApplied && prevApplied.qos_enabled !== applied.qos_enabled && <span className="text-dim">{String(prevApplied.qos_enabled)}→</span>}
              {String(applied.qos_enabled)}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono">
            <span className="text-muted">weights</span>
            <span className="flex gap-1.5">
              {TIERS.map(t => <DeltaVal key={t} prev={prevApplied?.weights?.[t]} cur={applied.weights[t]} />)}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono">
            <span className="text-muted">caps</span>
            <span className="flex gap-1.5">
              {Object.keys(applied.caps).map(b => <DeltaVal key={b} prev={prevApplied?.caps?.[b]} cur={applied.caps[b]} />)}
            </span>
          </div>
        </div>
      )}

      <span className="text-[9px] text-dim leading-snug">
        From live telemetry: objective, model-predicted p99 &amp; β (SLO attainment). Confidence intervals aren’t emitted by the controller yet.
      </span>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function WorkflowStudio() {
  const [nodes, setNodes] = useState<FlowNode[]>(DEFAULT_NODES);
  const [edges, setEdges] = useState<FlowEdge[]>(DEFAULT_EDGES);
  const [selectedId, setSelectedId] = useState<string | null>('n2');
  const [deployStatus, setDeployStatus] = useState<'idle' | 'compiling' | 'success' | 'error'>('idle');
  const [deployMsg, setDeployMsg] = useState<string | null>(null);
  const nextId = useRef(DEFAULT_NODES.length);
  const resetTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const selectedNode = nodes.find(n => n.id === selectedId) ?? null;
  const { ok, issues } = validatePipeline(nodes, edges);

  // ── Live sync from /ws/telemetry (globally connected in AppShell) ──────────────
  const [liveSync, setLiveSync] = useState(true);
  const liveConfig   = useTelemetryStore(s => s.latestFrame?.state?.config);
  const controllerDec = useTelemetryStore(s => s.latestFrame?.controller);
  const ctrlRunning  = useTelemetryStore(s => s.latestFrame?.stack?.controller ?? false);

  const hasLive   = !!liveConfig;
  const liveCaps  = gatesToCaps(liveConfig?.gates);
  const liveGates = liveConfig?.gates;
  const overlay: LiveOverlay = {
    active: liveSync && hasLive,
    weights: liveConfig?.weights,
    caps: liveCaps,
    qos: liveConfig?.qos_enabled,
  };
  const ctrlText = controllerStatus(controllerDec, ctrlRunning);

  // Track the previous decision's applied config so the inspector can show deltas.
  const [prevApplied, setPrevApplied] = useState<AppliedCfg | null>(null);
  const lastAppliedRef = useRef<AppliedCfg | null>(null);
  const lastDecTsRef = useRef<number | undefined>(undefined);
  useEffect(() => {
    const ts = controllerDec?.ts;
    if (ts === undefined || ts === lastDecTsRef.current) return;
    setPrevApplied(lastAppliedRef.current);
    lastAppliedRef.current = controllerDec?.applied ?? null;
    lastDecTsRef.current = ts;
  }, [controllerDec?.ts]);

  // Pulse a node briefly whenever its live value changes under the controller's hand.
  const [pulse, setPulse] = useState<Set<string>>(new Set());
  const pulseTimers = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());
  const prevLive = useRef<{ w?: string; c?: string; q?: boolean }>({});

  const schedId = nodes.find(n => n.kind === 'scheduler')?.id;
  const admId   = nodes.find(n => n.kind === 'admission')?.id;
  const monId   = nodes.find(n => n.kind === 'monitor')?.id;

  const wKey = JSON.stringify(liveConfig?.weights ?? null);
  const cKey = JSON.stringify(liveCaps ?? null);
  const qVal = liveConfig?.qos_enabled;

  useEffect(() => {
    if (!liveSync || !hasLive) return;
    const changed: string[] = [];
    if (prevLive.current.w !== undefined && prevLive.current.w !== wKey && schedId) changed.push(schedId);
    if (prevLive.current.c !== undefined && prevLive.current.c !== cKey && admId) changed.push(admId);
    if (prevLive.current.q !== undefined && prevLive.current.q !== qVal) {
      if (schedId) changed.push(schedId);
      if (monId) changed.push(monId);
    }
    prevLive.current = { w: wKey, c: cKey, q: qVal };
    if (!changed.length) return;
    setPulse(prev => { const next = new Set(prev); changed.forEach(id => next.add(id)); return next; });
    changed.forEach(id => {
      const existing = pulseTimers.current.get(id);
      if (existing) clearTimeout(existing);
      pulseTimers.current.set(id, setTimeout(() => {
        setPulse(prev => { const next = new Set(prev); next.delete(id); return next; });
        pulseTimers.current.delete(id);
      }, 1500));
    });
  }, [wKey, cKey, qVal, liveSync, hasLive, schedId, admId, monId]);

  // Backend utilization (in_flight / capacity) drives edge glow into each backend node.
  const backendLoad: Record<string, number> = {};
  if (liveSync && liveGates) {
    for (const n of nodes) {
      if (n.kind !== 'backend') continue;
      const g = liveGates[n.config.id as string];
      if (g && g.capacity > 0) backendLoad[n.id] = Math.min(1, g.in_flight / g.capacity);
    }
  }

  // Does the editable design diverge from what the controller is actually running?
  const drift = overlay.active && (
    (liveConfig?.qos_enabled !== undefined && pipelineToConfig(nodes).qos_enabled !== liveConfig.qos_enabled) ||
    (!!liveConfig?.weights && JSON.stringify(pipelineToConfig(nodes).weights) !== JSON.stringify({
      interactive: liveConfig.weights.interactive, batch: liveConfig.weights.batch, background: liveConfig.weights.background,
    }))
  );

  // Pull the controller's live values into the editable design (close the loop the other way).
  const adoptLive = () => {
    if (!liveConfig) return;
    setNodes(prev => prev.map(n => {
      if (n.kind === 'scheduler' && liveConfig.weights) {
        const type = liveConfig.qos_enabled ? (n.config.type === 'FIFO' ? 'WFQ' : n.config.type) : 'FIFO';
        return { ...n, config: { ...n.config, type, weights: { ...liveConfig.weights } } };
      }
      if (n.kind === 'admission' && liveCaps) {
        const patch: Record<string, unknown> = {};
        if (liveCaps.postgres_cap !== undefined) patch.postgres_cap = liveCaps.postgres_cap;
        if (liveCaps.api_cap !== undefined) patch.api_cap = liveCaps.api_cap;
        if (liveCaps.fs_cap !== undefined) patch.fs_cap = liveCaps.fs_cap;
        return { ...n, config: { ...n.config, ...patch } };
      }
      return n;
    }));
  };

  // ── Experiment runner ──────────────────────────────────────────────────────────
  const clientsNode = nodes.find(n => n.kind === 'clients');
  const perTier = useTelemetryStore(s => s.latestFrame?.state?.per_tier);
  const observedRps: Record<string, number> | undefined = perTier ? {
    interactive: perTier.interactive?.rate_rps ?? 0,
    batch: perTier.batch?.rate_rps ?? 0,
    background: perTier.background?.rate_rps ?? 0,
  } : undefined;

  const [expStatus, setExpStatus] = useState<ExpStatus>('idle');
  const [expRecord, setExpRecord] = useState<ExperimentRecord | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const expCounter = useRef(1);
  const elapsedTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  const makeExpId = (n: number) => {
    const d = new Date();
    const md = `${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
    return `E-${d.getFullYear()}-${md}-${String(n).padStart(3, '0')}`;
  };

  const stopElapsedTimer = () => {
    if (elapsedTimer.current) { clearInterval(elapsedTimer.current); elapsedTimer.current = null; }
  };
  const startElapsedTimer = (startedAtMs: number, duration: number) => {
    stopElapsedTimer();
    elapsedTimer.current = setInterval(() => {
      const e = (Date.now() - startedAtMs) / 1000;
      if (duration > 0 && e >= duration) {
        stopElapsedTimer();
        setElapsed(duration);
        setExpStatus('done');   // the generator self-terminates at its --duration
      } else {
        setElapsed(e);
      }
    }, 500);
  };

  // Clean up timers on unmount.
  useEffect(() => () => {
    stopElapsedTimer();
    pulseTimers.current.forEach(t => clearTimeout(t));
    if (resetTimer.current) clearTimeout(resetTimer.current);
  }, []);

  const narrowPattern = (p: LoadPattern): 'steady' | 'ramp' | 'burst' =>
    (p === 'ramp' || p === 'burst') ? p : 'steady';

  // Snapshot the control config as actually running (live) or as designed — so the
  // record is a faithful, replayable description of this run.
  const snapshotControl = () => {
    const base = pipelineToConfig(nodes);
    if (overlay.active && liveConfig) {
      return {
        qos: liveConfig.qos_enabled,
        weights: {
          interactive: liveConfig.weights.interactive,
          batch: liveConfig.weights.batch,
          background: liveConfig.weights.background,
        },
        caps: {
          postgres: liveConfig.gates?.postgres?.capacity ?? base.caps.postgres,
          external_api: liveConfig.gates?.external_api?.capacity ?? base.caps.external_api,
          fs: liveConfig.gates?.fs?.capacity ?? base.caps.fs,
        } as Record<BackendId, number>,
      };
    }
    return { qos: base.qos_enabled, weights: base.weights, caps: base.caps };
  };

  const beginRun = (agents: { interactive: number; batch: number; background: number }, duration: number, seed: number, pattern: LoadPattern) =>
    api.load.start(agents.interactive, agents.batch, agents.background, {
      duration: duration > 0 ? duration : undefined,
      seed,
      pattern: narrowPattern(pattern),
    });

  const failExp = (msg: string) => {
    setExpStatus('idle'); stopElapsedTimer(); setElapsed(0);
    setDeployStatus('error'); setDeployMsg(msg); scheduleReset(5000);
  };

  const startExperiment = async () => {
    const c = readClientConfig(clientsNode?.config ?? {});
    const snap = snapshotControl();
    const startedAtMs = Date.now();
    const record: ExperimentRecord = {
      id: makeExpId(expCounter.current++),
      seed: c.seed, pattern: c.pattern, duration: c.duration,
      agents: { interactive: c.interactive, batch: c.batch, background: c.background },
      qos: snap.qos, weights: snap.weights, caps: snap.caps, startedAtMs,
    };
    setExpRecord(record);
    setExpStatus('running');
    setElapsed(0);
    startElapsedTimer(startedAtMs, c.duration);
    try {
      await beginRun(record.agents, c.duration, c.seed, c.pattern);
    } catch {
      failExp('Load start failed — is the stack running?');
    }
  };

  const pauseExperiment = async () => {
    stopElapsedTimer();
    setExpStatus('paused');
    try { await api.load.stop(); } catch { /* already stopping */ }
  };

  const resumeExperiment = async () => {
    if (!expRecord) return;
    const startedAtMs = Date.now() - elapsed * 1000;   // continue the clock
    setExpStatus('running');
    startElapsedTimer(startedAtMs, expRecord.duration);
    try {
      await beginRun(expRecord.agents, expRecord.duration, expRecord.seed, expRecord.pattern);
    } catch {
      failExp('Resume failed — is the stack running?');
    }
  };

  const stopExperiment = async () => {
    stopElapsedTimer();
    setExpStatus('idle');
    setElapsed(0);
    try { await api.load.stop(); } catch { /* already stopped */ }
  };

  // Replay re-applies the record's control config AND its exact load (same seed).
  const replayExperiment = async () => {
    if (!expRecord) return;
    const startedAtMs = Date.now();
    const replayed: ExperimentRecord = { ...expRecord, id: makeExpId(expCounter.current++), startedAtMs };
    setExpRecord(replayed);
    setExpStatus('running');
    setElapsed(0);
    startElapsedTimer(startedAtMs, replayed.duration);
    try {
      await api.control.config(replayed.qos, replayed.weights, replayed.caps);
      await beginRun(replayed.agents, replayed.duration, replayed.seed, replayed.pattern);
    } catch {
      failExp('Replay failed — is the stack running?');
    }
  };

  const addNode = (kind: NodeKind, label: string) => {
    const id = `n${nextId.current++}`;
    const meta = NODE_META[kind];
    setNodes(prev => [...prev, {
      id, kind, label,
      x: 100 + Math.random() * 400, y: 320 + Math.random() * 80,
      config: { ...meta.defaultConfig },
    }]);
    setSelectedId(id);
  };

  const updateConfig = useCallback((cfg: Record<string, unknown>) => {
    setNodes(prev => prev.map(n => n.id === selectedId ? { ...n, config: cfg } : n));
  }, [selectedId]);

  const scheduleReset = (ms: number) => {
    if (resetTimer.current) clearTimeout(resetTimer.current);
    resetTimer.current = setTimeout(() => { setDeployStatus('idle'); setDeployMsg(null); }, ms);
  };

  const handleDeploy = async () => {
    // Refuse to actuate an invalid pipeline — don't push a broken config to the proxy.
    if (!ok) {
      setDeployStatus('error');
      setDeployMsg(issues[0] ?? 'Pipeline is invalid');
      scheduleReset(4000);
      return;
    }

    const cfg = pipelineToConfig(nodes);
    setDeployStatus('compiling');
    setDeployMsg(null);
    try {
      const res = await api.control.config(cfg.qos_enabled, cfg.weights, cfg.caps);
      const applied = res?.applied !== false;
      setDeployStatus(applied ? 'success' : 'error');
      const wStr = `IA ${cfg.weights.interactive} · B ${cfg.weights.batch} · BG ${cfg.weights.background}`;
      setDeployMsg(applied
        ? `Live: QoS ${cfg.qos_enabled ? 'ON' : 'OFF'} · weights ${wStr}`
        : 'Proxy rejected the configuration');
      scheduleReset(5000);
    } catch (err) {
      // Most common cause: the stack/proxy isn't running (make lab → Start Stack).
      setDeployStatus('error');
      setDeployMsg(err instanceof Error ? err.message : 'Deploy failed — is the stack running?');
      scheduleReset(5000);
    }
  };

  // Build edge SVG paths. Data edges into a backend carry that backend's live load.
  // ── React Flow model (draggable nodes + drag-to-connect, n8n-style) ──────────
  const rfNodes = nodes.map(n => {
    const meta = NODE_META[n.kind];
    const { subtitle, liveOn } = nodeDisplay(n, overlay, ctrlText);
    return {
      id: n.id,
      type: 'pipeline',
      position: { x: n.x, y: n.y },
      selected: n.id === selectedId,
      data: {
        kind: n.kind, label: n.label, subtitle,
        borderColor: meta.borderColor, color: meta.color,
        liveOn, pulsing: pulse.has(n.id),
      },
    };
  });

  const rfEdges = edges.map(e => {
    const from = nodes.find(n => n.id === e.from);
    const to   = nodes.find(n => n.id === e.to);
    const isControl = from?.kind === 'monitor';
    const load = to?.kind === 'backend' ? (backendLoad[to.id] ?? 0) : 0;
    const stroke = isControl ? 'var(--controller)'
      : load > 0.66 ? 'var(--hot)' : load > 0.33 ? 'var(--warning)' : 'var(--border-strong)';
    return {
      id: e.id, source: e.from, target: e.to,
      animated: !isControl,
      style: { stroke, strokeWidth: isControl ? 1 : 1.5 + load * 2.5, strokeDasharray: isControl ? '5 4' : undefined },
    };
  });

  // Drag → write node positions back to the model; also handle select + delete.
  const onNodesChange = useCallback((changes: NodeChange[]) => {
    setNodes(prev => {
      let next = prev;
      for (const c of changes) {
        if (c.type === 'position' && c.position) {
          const pos = c.position;
          next = next.map(n => (n.id === c.id ? { ...n, x: pos.x, y: pos.y } : n));
        } else if (c.type === 'remove') {
          next = next.filter(n => n.id !== c.id);
        }
      }
      return next;
    });
    const sel = changes.find(c => c.type === 'select' && (c as { selected?: boolean }).selected);
    if (sel && 'id' in sel) setSelectedId((sel as { id: string }).id);
  }, []);

  // Delete edges removed on the canvas.
  const onEdgesChange = useCallback((changes: EdgeChange[]) => {
    const removed = changes.filter(c => c.type === 'remove').map(c => (c as { id: string }).id);
    if (removed.length) setEdges(prev => prev.filter(e => !removed.includes(e.id)));
  }, []);

  // Drag from one node's right port to another's left port → new edge.
  const onConnect = useCallback((conn: Connection) => {
    if (!conn.source || !conn.target || conn.source === conn.target) return;
    setEdges(prev => {
      if (prev.some(e => e.from === conn.source && e.to === conn.target)) return prev;
      return [...prev, { id: `e-${conn.source}-${conn.target}-${prev.length}`, from: conn.source!, to: conn.target! }];
    });
  }, []);

  // Reset the canvas back to the default pipeline (deep-copied so edits don't mutate the defaults).
  const resetPipeline = () => {
    setNodes(DEFAULT_NODES.map(n => ({ ...n, config: { ...n.config } })));
    setEdges(DEFAULT_EDGES.map(e => ({ ...e })));
    setSelectedId('n2');
    nextId.current = DEFAULT_NODES.length;
  };

  return (
    <div className="h-full flex flex-col overflow-hidden" style={{ background: 'var(--bg)', color: 'var(--ink)', fontFamily: 'var(--font-sans)' }}>

      {/* ── Header ── */}
      <div className="flex items-center justify-between px-5 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
        <div>
          <h1 className="text-sm font-bold tracking-tight">QoS Workflow Studio</h1>
          <p className="text-[10px]" style={{ color: 'var(--muted)' }}>
            Design and hot-deploy scheduling pipeline configurations
          </p>
        </div>
        <div className="flex items-center gap-3">
          {/* Reset canvas to the default pipeline */}
          <button onClick={resetPipeline}
            title="Reset to the default pipeline"
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[10px] font-bold border border-border text-muted hover:text-text hover:bg-white/5 transition-all">
            <RotateCcw size={12} /> Reset
          </button>
          {/* Live-sync toggle + connection status */}
          <button onClick={() => setLiveSync(v => !v)}
            title={hasLive ? 'Telemetry connected' : 'No telemetry — start the stack'}
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[10px] font-bold border transition-all ${
              liveSync && hasLive ? 'border-interactive bg-interactive/10 text-interactive'
              : liveSync ? 'border-border-strong text-muted'
              : 'border-border text-dim'
            }`}>
            {liveSync && hasLive
              ? <><Radio size={12} className="animate-pulse" /> LIVE</>
              : liveSync
                ? <><WifiOff size={12} /> Waiting…</>
                : <><Radio size={12} /> Sync off</>}
          </button>
          {/* Deploy result / error message */}
          {deployMsg && (
            <span className={`text-[10px] font-mono max-w-[320px] truncate ${
              deployStatus === 'error' ? 'text-danger' : 'text-interactive'
            }`} title={deployMsg}>
              {deployMsg}
            </span>
          )}
          {/* Validation indicator */}
          <div className={`flex items-center gap-1.5 text-[10px] font-semibold ${ok ? 'text-interactive' : 'text-warning'}`}>
            {ok ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
            {ok ? 'Pipeline Valid' : `${issues.length} issue${issues.length > 1 ? 's' : ''}`}
          </div>
          <button onClick={handleDeploy}
            className={`flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-bold transition-all ${
              deployStatus === 'compiling' ? 'bg-controller/20 text-controller' :
              deployStatus === 'success'   ? 'bg-interactive/20 text-interactive' :
              deployStatus === 'error'     ? 'bg-danger/20 text-danger' :
              'text-black'
            }`}
            style={deployStatus === 'idle' ? { background: 'var(--int)' } : {}}>
            {deployStatus === 'compiling' ? <><Settings2 size={13} className="animate-spin" /> Compiling…</> :
             deployStatus === 'success'   ? <><ShieldCheck size={13} /> Deployed!</> :
             deployStatus === 'error'     ? <><AlertTriangle size={13} /> Invalid Pipeline</> :
             <><Play size={13} /> Compile & Deploy</>}
          </button>
        </div>
      </div>

      {/* ── Drift strip: design diverges from the controller's live state ── */}
      {drift && (
        <div className="flex items-center justify-between px-5 py-1.5 border-b shrink-0 bg-warning/15"
          style={{ borderColor: 'var(--line)' }}>
          <span className="flex items-center gap-1.5 text-[10px] text-warning">
            <AlertTriangle size={11} />
            Controller is running a different config than your design — canvas shows live values.
          </span>
          <button onClick={adoptLive}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[10px] font-bold border border-warning text-warning hover:bg-warning/15 transition-all">
            <DownloadCloud size={11} /> Adopt live into design
          </button>
        </div>
      )}

      <div className="flex-1 flex overflow-hidden">

        {/* ── Left Palette ── */}
        <div className="w-52 border-r flex flex-col gap-1 p-3 overflow-y-auto shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
          <span className="text-[9px] uppercase tracking-widest font-semibold text-muted mb-1 px-1">Pipeline Blocks</span>
          {PALETTE_ITEMS.map(item => {
            const meta = NODE_META[item.kind];
            return (
              <button key={item.kind} onClick={() => addNode(item.kind, item.label)}
                className="flex items-center gap-2 px-3 py-2.5 rounded-lg text-left text-xs hover:bg-white/5 transition-all group border"
                style={{ borderColor: `${meta.borderColor}33`, background: meta.color }}>
                <div className="w-1.5 h-8 rounded-full" style={{ background: meta.borderColor }} />
                <div className="flex flex-col">
                  <span className="font-semibold" style={{ color: meta.borderColor }}>{item.label}</span>
                  <span className="text-[9px] text-muted">{meta.desc}</span>
                </div>
                <Plus size={12} className="ml-auto text-dim group-hover:text-muted" />
              </button>
            );
          })}

          {/* Validation issues */}
          {issues.length > 0 && (
            <div className="mt-3 border-t border-border pt-3 flex flex-col gap-1.5">
              <span className="text-[9px] uppercase tracking-widest font-semibold text-warning">Issues</span>
              {issues.map((issue, i) => (
                <div key={i} className="text-[9px] text-warning bg-warning/15 rounded p-1.5 leading-tight">
                  {issue}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* ── Canvas (React Flow — drag nodes, drag ports to connect) ── */}
        <div className="flex-1 relative overflow-hidden">
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            nodeTypes={PIPELINE_NODE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_, n) => setSelectedId(n.id)}
            onPaneClick={() => setSelectedId(null)}
            fitView
            fitViewOptions={{ padding: 0.2, maxZoom: 1.2 }}
            minZoom={0.3}
            maxZoom={2}
            defaultEdgeOptions={{ animated: true }}
            proOptions={{ hideAttribution: true }}
            style={{ background: 'var(--bg)' }}
          >
            <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="var(--border)" />
            <Controls
              style={{ background: 'var(--panel)', border: '1px solid var(--line2)', borderRadius: 8 }}
            />
          </ReactFlow>
        </div>

        {/* ── Right Config Panel ── */}
        <div className="w-72 border-l overflow-y-auto p-4 flex flex-col gap-4 shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
          {selectedNode ? (
            <>
              <div className="flex items-center justify-between">
                <span className="text-[9px] uppercase tracking-widest font-semibold text-muted">Block Config</span>
                <button onClick={() => { setNodes(p => p.filter(n => n.id !== selectedId)); setSelectedId(null); }}
                  className="text-danger/60 hover:text-danger transition-all">
                  <Trash2 size={13} />
                </button>
              </div>
              <ConfigPanel node={selectedNode} onChange={updateConfig} live={overlay} observedRps={observedRps} />
              {selectedNode.kind === 'monitor' && (
                <div className="border-t border-border pt-3 flex flex-col gap-2">
                  <span className="text-[9px] uppercase tracking-widest font-semibold text-controller flex items-center gap-1.5">
                    <Cpu size={11} /> Controller Inspector
                  </span>
                  <ControllerInspector decision={controllerDec} prevApplied={prevApplied}
                    observed={perTier} running={ctrlRunning} />
                </div>
              )}
            </>
          ) : (
            <div className="flex flex-col items-center justify-center h-40 gap-2" style={{ color: 'var(--dim)' }}>
              <Settings2 size={24} />
              <span className="text-xs text-center">Click a node to configure its parameters</span>
            </div>
          )}

          {/* Pipeline summary */}
          <div className="border-t border-border pt-4 mt-auto flex flex-col gap-2">
            <span className="text-[9px] uppercase tracking-widest font-semibold text-muted">Pipeline Summary</span>
            <div className="flex flex-col gap-1 text-[10px] font-mono text-muted">
              <span>Nodes: <strong className="text-text">{nodes.length}</strong></span>
              <span>Edges: <strong className="text-text">{edges.length}</strong></span>
              <span>Scheduler: <strong style={{ color: 'var(--warning)' }}>{(nodes.find(n => n.kind === 'scheduler')?.config?.type as string) ?? '—'}</strong></span>
              <span>Backends: <strong className="text-interactive">{nodes.filter(n => n.kind === 'backend').length}</strong></span>
            </div>
          </div>
        </div>

      </div>

      {/* ── Experiment transport bar ── */}
      {(() => {
        const c = readClientConfig(clientsNode?.config ?? {});
        const totalAgents = c.interactive + c.batch + c.background;
        const pct = c.duration > 0 ? Math.min(1, elapsed / c.duration) : 0;
        const statusColor =
          expStatus === 'running' ? 'var(--interactive)' :
          expStatus === 'paused'  ? 'var(--warning)' :
          expStatus === 'done'    ? 'var(--batch)' : 'var(--text-muted)';
        const rec = expRecord;
        return (
          <div className="flex items-center gap-4 px-5 py-2 border-t shrink-0"
            style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>

            {/* Status + experiment id */}
            <div className="flex items-center gap-2 shrink-0">
              <FlaskConical size={14} style={{ color: statusColor }} />
              <div className="flex flex-col leading-tight">
                <span className="text-[11px] font-bold font-mono" style={{ color: statusColor }}>
                  {rec ? rec.id : 'No experiment'}
                </span>
                <span className="text-[9px] uppercase tracking-widest font-semibold" style={{ color: 'var(--muted)' }}>
                  {expStatus === 'running' ? 'Running' : expStatus === 'paused' ? 'Paused'
                    : expStatus === 'done' ? 'Complete' : 'Ready'}
                </span>
              </div>
            </div>

            {/* Config summary */}
            <div className="flex items-center gap-3 text-[10px] font-mono shrink-0" style={{ color: 'var(--muted)' }}>
              <span className="capitalize" style={{ color: 'var(--batch)' }}>{c.pattern}</span>
              <span>agents <strong className="text-text">{totalAgents}</strong> ({c.interactive}/{c.batch}/{c.background})</span>
              <span>seed <strong className="text-text">{c.seed}</strong></span>
            </div>

            {/* Progress */}
            <div className="flex-1 flex items-center gap-2 min-w-[120px]">
              <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--line2)' }}>
                <div className="h-full rounded-full transition-all"
                  style={{
                    width: c.duration > 0 ? `${pct * 100}%` : (expStatus === 'running' ? '100%' : '0%'),
                    background: statusColor,
                    opacity: c.duration > 0 ? 1 : 0.35,
                  }} />
              </div>
              <span className="text-[10px] font-mono w-[86px] text-right" style={{ color: 'var(--muted)' }}>
                <Clock size={9} className="inline mb-0.5" /> {elapsed.toFixed(0)}s
                {c.duration > 0 ? ` / ${c.duration}s` : ' / ∞'}
              </span>
            </div>

            {/* Transport controls */}
            <div className="flex items-center gap-1.5 shrink-0">
              {(expStatus === 'idle' || expStatus === 'done') && (
                <button onClick={startExperiment}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold text-black"
                  style={{ background: 'var(--int)' }}>
                  <Play size={13} /> Start
                </button>
              )}
              {expStatus === 'running' && (
                <button onClick={pauseExperiment}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold border border-warning text-warning hover:bg-warning/10">
                  <Pause size={13} /> Pause
                </button>
              )}
              {expStatus === 'paused' && (
                <button onClick={resumeExperiment}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold text-black"
                  style={{ background: 'var(--int)' }}>
                  <Play size={13} /> Resume
                </button>
              )}
              {(expStatus === 'running' || expStatus === 'paused') && (
                <button onClick={stopExperiment}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold border border-danger text-danger hover:bg-danger/10">
                  <Square size={12} /> Stop
                </button>
              )}
              {(expStatus === 'idle' || expStatus === 'done') && rec && (
                <button onClick={replayExperiment} title="Re-apply this run's config + load (same seed)"
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold border border-border-strong text-text hover:bg-white/5">
                  <RotateCcw size={12} /> Replay
                </button>
              )}
            </div>
          </div>
        );
      })()}
    </div>
  );
}
