import React, { useState } from 'react';
import { EChart } from '../../components/common';
import { useTelemetryStore } from '../../store/telemetryStore';
import { Clock, RefreshCw, BarChart3, ShieldAlert } from 'lucide-react';

export function Metrics() {
  const [timeWindow, setTimeWindow] = useState<'5m' | '1h' | '24h'>('5m');
  const history = useTelemetryStore(s => s.history);

  // Generate simulated time stamps based on history
  const timeLabels = history.interactiveP99.map((_, i) => `${i}s`);

  const latencyOptions = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: 'rgba(15, 19, 24, 0.95)' },
    legend: { data: ['Interactive p99', 'Batch p99', 'SLO Target'], textStyle: { color: 'var(--muted)' } },
    grid: { left: '5%', right: '3%', top: '15%', bottom: '15%' },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: timeLabels,
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--dim)' },
    },
    yAxis: {
      type: 'value',
      name: 'Latency (ms)',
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
      },
      {
        name: 'Batch p99',
        data: history.interactiveP99.map(d => d.val * 3.5 + 40),
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { color: '#8ab4f8', width: 2 },
      },
      {
        name: 'SLO Target',
        data: timeLabels.map(() => 150),
        type: 'line',
        lineStyle: { color: '#fca5a5', width: 1.5, type: 'dashed' },
        showSymbol: false,
      },
    ],
  } as any;

  const throughputOptions = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis', backgroundColor: 'rgba(15, 19, 24, 0.95)' },
    legend: { data: ['Total Throughput', 'Error Rate'], textStyle: { color: 'var(--muted)' } },
    grid: { left: '5%', right: '3%', top: '15%', bottom: '15%' },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: timeLabels,
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--dim)' },
    },
    yAxis: {
      type: 'value',
      name: 'RPS / Errors',
      splitLine: { lineStyle: { color: 'var(--line)' } },
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--muted)' },
    },
    series: [
      {
        name: 'Total Throughput',
        data: history.throughput.map(d => d.val),
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { color: '#8ab4f8', width: 2 },
      },
      {
        name: 'Error Rate',
        data: history.throughput.map(d => (d.val > 200 ? 5 : 0)),
        type: 'line',
        smooth: true,
        showSymbol: false,
        lineStyle: { color: '#fca5a5', width: 1.5 },
      },
    ],
  } as any;

  return (
    <div className="h-full flex flex-col overflow-hidden bg-[#080a0e]" style={{ color: 'var(--ink)' }}>
      {/* Header Observability Panel */}
      <div className="flex items-center justify-between px-5 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
        <div className="flex items-center gap-2">
          <BarChart3 size={16} className="text-controller" />
          <h1 className="text-sm font-bold">Telemetry Observatory</h1>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <div className="flex bg-[#0f1218] rounded-lg p-0.5 border" style={{ borderColor: 'var(--line)' }}>
            {(['5m', '1h', '24h'] as const).map(window => (
              <button
                key={window}
                onClick={() => setTimeWindow(window)}
                className={`px-3 py-1 rounded-md transition-all font-semibold ${
                  timeWindow === window ? 'bg-controller/20 text-controller' : 'text-muted hover:text-text'
                }`}
              >
                {window}
              </button>
            ))}
          </div>
          <button className="p-1.5 rounded-lg border hover:bg-white/5" style={{ borderColor: 'var(--line)' }}>
            <RefreshCw size={13} className="text-muted" />
          </button>
        </div>
      </div>

      {/* Grid of Observability Panels */}
      <div className="flex-1 overflow-y-auto p-5 grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Panel 1: Latency */}
        <div className="rounded-xl border p-4 flex flex-col justify-between" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <span className="text-[10px] font-semibold uppercase tracking-widest text-muted mb-3 block">
            Response Latency (Percentiles vs SLO)
          </span>
          <div className="h-64 w-full">
            <EChart options={latencyOptions} style={{ height: '100%' }} />
          </div>
        </div>

        {/* Panel 2: Throughput */}
        <div className="rounded-xl border p-4 flex flex-col justify-between" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <span className="text-[10px] font-semibold uppercase tracking-widest text-muted mb-3 block">
            Transaction Throughput & Failures
          </span>
          <div className="h-64 w-full">
            <EChart options={throughputOptions} style={{ height: '100%' }} />
          </div>
        </div>
      </div>
    </div>
  );
}
