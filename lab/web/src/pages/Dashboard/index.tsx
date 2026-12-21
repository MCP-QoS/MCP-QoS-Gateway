import React, { useEffect, useState } from 'react';
import { useTelemetryStore } from '../../store/telemetryStore';
import { useSessionStore } from '../../store/sessionStore';
import { useInteractiveP99, useStackStatus } from '../../store/selectors';
import { api } from '../../services/api';
import { EChart } from '../../components/common';
import { Activity, ShieldAlert, Cpu, CheckCircle2, AlertTriangle, Layers } from 'lucide-react';

interface EventLog {
  ts: string;
  type: 'info' | 'warn' | 'alert' | 'success';
  message: string;
}

// One harness control row. Both buttons stay fully visible: START is a solid light
// button (the "go" action), STOP is an outline button. A small dot marks live state.
function ActuationRow({ label, running, onStart, onStop, startLabel = 'START' }: {
  label: string; running: boolean; onStart: () => void; onStop: () => void; startLabel?: string;
}) {
  return (
    <div className="flex items-center justify-between border-b border-border pb-2 last:border-b-0 last:pb-0">
      <span className="flex items-center gap-2 text-muted">
        <span
          className="w-1.5 h-1.5 rounded-full shrink-0"
          style={{ background: running ? 'var(--interactive)' : 'var(--border-strong)' }}
        />
        {label}
      </span>
      <div className="flex gap-2">
        <button
          onClick={onStart}
          className="px-3 py-1 rounded-md font-bold text-[10px] bg-interactive text-bg hover:bg-interactive/90 transition-colors"
        >
          {startLabel}
        </button>
        <button
          onClick={onStop}
          className="px-3 py-1 rounded-md font-bold text-[10px] border border-border-strong text-text hover:bg-surface-2 transition-colors"
        >
          STOP
        </button>
      </div>
    </div>
  );
}

export function Dashboard() {
  const frame = useTelemetryStore(s => s.latestFrame);
  const p99 = useInteractiveP99();
  const stack = useStackStatus();
  const history = useTelemetryStore(s => s.history);

  const { stackRunning, setStackRunning, loadRunning, setLoadRunning, controllerRunning, setControllerRunning } = useSessionStore();

  const [eventFeed, setEventFeed] = useState<EventLog[]>([
    { ts: new Date().toLocaleTimeString(), type: 'info', message: 'MCP-QoS Laboratory initialization completed.' },
  ]);

  // Push backend state changes into event feed
  useEffect(() => {
    if (!frame) return;
    const newLogs: EventLog[] = [];
    const time = new Date().toLocaleTimeString();

    if (frame.controller?.regime_change) {
      newLogs.push({ ts: time, type: 'warn', message: 'QPC Controller detected regime change: cliff proximity.' });
    }
    if (frame.controller?.capacity_shift && frame.controller.capacity_shift.length > 0) {
      newLogs.push({ ts: time, type: 'alert', message: `CAPACITY SHIFT DETECTED: bottleneck migrates to ${frame.controller.capacity_shift.join(', ')}` });
    }
    if (frame.controller?.placement_changed) {
      newLogs.push({ ts: time, type: 'success', message: 'Controller updated admission placements successfully.' });
    }

    if (newLogs.length > 0) {
      setEventFeed(prev => [...newLogs, ...prev].slice(0, 20));
    }
  }, [frame]);

  const throughput = frame
    ? Object.values(frame.state?.per_tier ?? {}).reduce((a, t) => a + t.rate_rps, 0)
    : 0;

  const activeExperiment = frame?.controller ? 'QPC Active Placement' : 'Baseline (Uncontended)';
  const qosOn = frame?.state?.config.qos_enabled;

  // Chart configs
  const latencyChartOpts = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: 'rgba(15, 19, 24, 0.95)' },
    grid: { left: '10%', right: '5%', top: '15%', bottom: '15%' },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: history.interactiveP99.map((_, i) => `${i}s`),
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'ms',
      splitLine: { lineStyle: { color: 'var(--line)' } },
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--muted)' },
    },
    series: [
      {
        name: 'Interactive p99',
        data: history.interactiveP99.map(d => d.val),
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { color: '#6ee7b7', width: 2 },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [{ offset: 0, color: 'rgba(78,227,155,0.2)' }, { offset: 1, color: 'rgba(78,227,155,0)' }]
          }
        }
      },
    ],
  } as any;

  const throughputChartOpts = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: 'rgba(15, 19, 24, 0.95)' },
    grid: { left: '10%', right: '5%', top: '15%', bottom: '15%' },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: history.throughput.map((_, i) => `${i}s`),
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'rps',
      splitLine: { lineStyle: { color: 'var(--line)' } },
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--muted)' },
    },
    series: [
      {
        name: 'Throughput',
        data: history.throughput.map(d => d.val),
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { color: '#8ab4f8', width: 2 },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [{ offset: 0, color: 'rgba(84,166,255,0.2)' }, { offset: 1, color: 'rgba(84,166,255,0)' }]
          }
        }
      },
    ],
  } as any;

  const startStack = async () => { await api.stack.start(false, 8); setStackRunning(true); };
  const stopStack = async () => { await api.stack.stop(); setStackRunning(false); };
  const startLoad = async () => { await api.load.start(4, 12, 12); setLoadRunning(true); };
  const stopLoad = async () => { await api.load.stop(); setLoadRunning(false); };
  const startCtrl = async () => { await api.controller.start(); setControllerRunning(true); };
  const stopCtrl = async () => { await api.controller.stop(); setControllerRunning(false); };

  return (
    <div className="h-full flex flex-col gap-4 p-5 overflow-auto bg-[#080a0e]" style={{ fontFamily: 'var(--font-sans)' }}>
      {/* 1. Live Experiment HUD */}
      <div className="rounded-xl border p-4 flex flex-wrap items-center justify-between gap-4" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg flex items-center justify-center bg-controller/40 border border-controller/30">
            <Activity size={18} className="text-controller" />
          </div>
          <div>
            <span className="text-[10px] font-semibold text-muted uppercase tracking-widest block">Live Experiment Profile</span>
            <span className="text-sm font-bold text-white font-mono">{activeExperiment}</span>
          </div>
        </div>
        
        <div className="flex gap-6">
          <div className="text-right">
            <span className="text-[9px] uppercase tracking-wider text-muted">SLO p99 Threshold</span>
            <span className="text-xs font-bold font-mono text-interactive block">≤ 150 ms</span>
          </div>
          <div className="text-right">
            <span className="text-[9px] uppercase tracking-wider text-muted">Status</span>
            <span className={`text-xs font-bold font-mono block ${stack ? 'text-interactive' : 'text-warning'}`}>
              {stack ? 'ONLINE (LIVE)' : 'STATION IDLE'}
            </span>
          </div>
          <div className="text-right">
            <span className="text-[9px] uppercase tracking-wider text-muted">WFQ Scheduling</span>
            <span className={`text-xs font-bold font-mono block ${qosOn ? 'text-controller' : 'text-muted'}`}>
              {qosOn ? 'ACTIVE' : 'STATIC'}
            </span>
          </div>
        </div>
      </div>

      {/* 2. Top-level KPIs & Sparklines */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Interactive p99 */}
        <div className="rounded-xl border p-4 flex flex-col justify-between h-44" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <div className="flex justify-between items-start">
            <div>
              <span className="text-[9px] font-semibold uppercase tracking-widest text-muted">Interactive p99</span>
              <h2 className="text-2xl font-bold font-mono text-interactive mt-1">
                {p99 ? `${p99.toFixed(0)}` : '—'}<span className="text-xs font-normal text-muted ml-1">ms</span>
              </h2>
            </div>
            <span className="text-[9px] px-1.5 py-0.5 rounded font-mono bg-interactive/10 text-interactive">SLO TARGET</span>
          </div>
          <div className="h-16 w-full">
            <EChart options={latencyChartOpts} style={{ height: '100%' }} />
          </div>
        </div>

        {/* Throughput */}
        <div className="rounded-xl border p-4 flex flex-col justify-between h-44" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <div className="flex justify-between items-start">
            <div>
              <span className="text-[9px] font-semibold uppercase tracking-widest text-muted">Total Throughput</span>
              <h2 className="text-2xl font-bold font-mono text-batch mt-1">
                {throughput ? `${throughput.toFixed(1)}` : '—'}<span className="text-xs font-normal text-muted ml-1">rps</span>
              </h2>
            </div>
            <span className="text-[9px] px-1.5 py-0.5 rounded font-mono bg-batch/10 text-batch font-semibold">MEASURED</span>
          </div>
          <div className="h-16 w-full">
            <EChart options={throughputChartOpts} style={{ height: '100%' }} />
          </div>
        </div>

        {/* CPU & Resources */}
        <div className="rounded-xl border p-4 flex flex-col justify-between h-44" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <div>
            <span className="text-[9px] font-semibold uppercase tracking-widest text-muted">System Resources</span>
            <div className="flex items-center gap-2 mt-2">
              <Cpu size={14} className="text-controller" />
              <span className="text-xs text-text font-mono">Admission Nodes</span>
            </div>
          </div>
          <div className="flex flex-col gap-2">
            <div className="flex justify-between text-[10px]">
              <span className="text-muted">Node Memory Load</span>
              <span className="text-text font-semibold font-mono">42.8%</span>
            </div>
            <div className="w-full h-1.5 bg-surface rounded-full overflow-hidden">
              <div className="h-full bg-controller rounded-full" style={{ width: '42.8%' }} />
            </div>
          </div>
        </div>
      </div>

      {/* 3. Middle Section: Controls vs Event Timeline */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Quick Start Controls */}
        <div className="rounded-xl border p-4 flex flex-col gap-3" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <span className="text-[10px] font-semibold uppercase tracking-widest text-muted">Harness Actuations</span>
          <div className="flex flex-col gap-3 text-xs">
            <ActuationRow label="Stack (Stub/Proxy)" running={stackRunning} onStart={startStack} onStop={stopStack} />
            <ActuationRow label="Load Generator" running={loadRunning} onStart={startLoad} onStop={stopLoad} startLabel="RUN" />
            <ActuationRow label="QPC Controller" running={controllerRunning} onStart={startCtrl} onStop={stopCtrl} />
          </div>
        </div>

        {/* Live System Event Feed / Timeline */}
        <div className="md:col-span-2 rounded-xl border p-4 flex flex-col h-48 overflow-hidden" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <span className="text-[10px] font-semibold uppercase tracking-widest text-muted mb-2 block">System Event Feed</span>
          <div className="flex-1 overflow-y-auto flex flex-col gap-2 pr-1 font-mono text-[10px]">
            {eventFeed.map((ev, i) => {
              const icons = {
                info: <CheckCircle2 size={12} className="text-batch" />,
                warn: <AlertTriangle size={12} className="text-warning" />,
                alert: <ShieldAlert size={12} className="text-danger" />,
                success: <CheckCircle2 size={12} className="text-interactive" />,
              };
              return (
                <div key={i} className="flex gap-2 items-start py-1 border-b border-border">
                  <span className="text-dim font-semibold shrink-0">{ev.ts}</span>
                  <span className="shrink-0">{icons[ev.type]}</span>
                  <span className="text-text">{ev.message}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
