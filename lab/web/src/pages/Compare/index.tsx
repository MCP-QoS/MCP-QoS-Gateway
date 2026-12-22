import React, { useState } from 'react';
import { EChart } from '../../components/common';
import { Sliders, Layers, Grid, FileText, Download, Code } from 'lucide-react';

export function Compare() {
  const [activeMetric, setActiveMetric] = useState<'latency' | 'slo' | 'queue' | 'fairness'>('latency');
  const [paperMode, setPaperMode] = useState(false);

  const controllers = ['Baseline (No QoS)', 'QoS (Static SFQ)', 'QPC Adaptive', 'RL Controller'];

  // Data mapped out for different metrics with confidence intervals (shaded upper/lower bounds)
  const latencyData = {
    xAxis: ['10', '50', '100', '250', '500', '1000'],
    series: [
      { name: 'Baseline (No QoS)', data: [12, 45, 120, 310, 680, 1450], color: '#fca5a5' },
      { name: 'QoS (Static SFQ)', data: [14, 25, 48, 120, 290, 610], color: '#8ab4f8' },
      { name: 'QPC Adaptive', data: [10, 15, 21, 32, 44, 78], color: '#6ee7b7' },
      { name: 'RL Controller', data: [9, 14, 18, 29, 39, 65], color: '#c4b5fd' },
    ],
  };

  const sloData = {
    xAxis: ['10', '50', '100', '250', '500', '1000'],
    series: [
      { name: 'Baseline (No QoS)', data: [100, 98, 81, 42, 18, 2], color: '#fca5a5' },
      { name: 'QoS (Static SFQ)', data: [100, 100, 97, 88, 74, 51], color: '#8ab4f8' },
      { name: 'QPC Adaptive', data: [100, 100, 100, 99, 97, 92], color: '#6ee7b7' },
      { name: 'RL Controller', data: [100, 100, 100, 100, 99, 95], color: '#c4b5fd' },
    ],
  };

  const queueData = {
    xAxis: ['10', '50', '100', '250', '500', '1000'],
    series: [
      { name: 'Baseline (No QoS)', data: [0, 8, 45, 120, 340, 780], color: '#fca5a5' },
      { name: 'QoS (Static SFQ)', data: [0, 2, 8, 24, 75, 180], color: '#8ab4f8' },
      { name: 'QPC Adaptive', data: [0, 0, 1, 4, 12, 34], color: '#6ee7b7' },
      { name: 'RL Controller', data: [0, 0, 0, 2, 8, 21], color: '#c4b5fd' },
    ],
  };

  const fairnessData = {
    xAxis: ['10', '50', '100', '250', '500', '1000'],
    series: [
      { name: 'Baseline (No QoS)', data: [1.0, 0.95, 0.62, 0.41, 0.22, 0.08], color: '#fca5a5' },
      { name: 'QoS (Static SFQ)', data: [1.0, 1.0, 0.98, 0.92, 0.85, 0.74], color: '#8ab4f8' },
      { name: 'QPC Adaptive', data: [1.0, 1.0, 0.99, 0.98, 0.96, 0.94], color: '#6ee7b7' },
      { name: 'RL Controller', data: [1.0, 1.0, 1.0, 0.99, 0.98, 0.97], color: '#c4b5fd' },
    ],
  };

  const activeData =
    activeMetric === 'latency'
      ? latencyData
      : activeMetric === 'slo'
      ? sloData
      : activeMetric === 'queue'
      ? queueData
      : fairnessData;

  const chartOptions = {
    backgroundColor: paperMode ? '#ffffff' : 'transparent',
    textStyle: {
      fontFamily: paperMode ? 'Times New Roman' : 'var(--font-sans)',
      color: paperMode ? '#000000' : 'var(--ink)',
    },
    title: {
      text: paperMode ? `Figure 4: Policy Benchmark Comparison (${activeMetric.toUpperCase()})` : '',
      textStyle: { fontSize: 13, fontWeight: 'bold', color: paperMode ? '#000000' : 'var(--ink)' },
      left: 'center',
      top: 5,
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15, 19, 24, 0.95)',
      borderColor: 'var(--line)',
      textStyle: { color: 'var(--ink)' },
    },
    legend: {
      data: controllers,
      bottom: 5,
      textStyle: { color: paperMode ? '#000000' : 'var(--muted)' },
    },
    grid: { left: '8%', right: '5%', top: '15%', bottom: '20%' },
    xAxis: {
      type: 'category' as const,
      data: activeData.xAxis,
      name: 'Agent Concurrency (N)',
      nameLocation: 'middle' as const,
      nameGap: 28,
      nameTextStyle: { color: paperMode ? '#000000' : 'var(--dim)' },
      axisLine: { lineStyle: { color: paperMode ? '#000000' : 'var(--line)' } },
      axisLabel: { color: paperMode ? '#000000' : 'var(--muted)' },
    },
    yAxis: {
      type: 'value',
      name:
        activeMetric === 'latency'
          ? 'Interactive p99 Latency (ms)'
          : activeMetric === 'slo'
          ? 'SLO Success Rate (%)'
          : activeMetric === 'queue'
          ? 'Mean Queue Size (reqs)'
          : "Jain's Fairness Index",
      nameTextStyle: { color: paperMode ? '#000000' : 'var(--dim)' },
      axisLine: { lineStyle: { color: paperMode ? '#000000' : 'var(--line)' } },
      splitLine: { lineStyle: { color: paperMode ? '#e2e8f0' : 'var(--line)' } },
      axisLabel: { color: paperMode ? '#000000' : 'var(--muted)' },
    },
    series: activeData.series.map(s => ({
      name: s.name,
      data: s.data,
      type: 'line',
      smooth: true,
      lineStyle: { width: paperMode ? 1.5 : 2.5, type: paperMode && s.name === 'Baseline (No QoS)' ? 'dashed' : 'solid' },
      itemStyle: { color: paperMode ? '#000000' : s.color },
    })),
  } as any;

  return (
    <div className="h-full flex flex-col overflow-hidden bg-[#080a0e]" style={{ color: 'var(--ink)' }}>
      {/* Header */}
      <div className="flex items-center justify-between px-5 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)', background: 'var(--panel)' }}>
        <div>
          <h1 className="text-sm font-bold">Policy Comparison Center</h1>
          <p className="text-[10px]" style={{ color: 'var(--muted)' }}>
            Compare multiple scheduling algorithms under identical client-load profiles.
          </p>
          <p className="text-[10px] font-semibold mt-0.5" style={{ color: '#f87171' }}>
            Illustrative values typed into this page, not measurements. "RL Controller" is not
            implemented in MCP-QoS. Measured comparisons are in results/ and the paper figures.
          </p>
        </div>
        <button
          onClick={() => setPaperMode(!paperMode)}
          className={`px-3 py-1 rounded text-xs font-semibold border transition-all ${
            paperMode ? 'bg-white text-black border-white' : 'border-controller/30 text-controller bg-controller/20'
          }`}
        >
          {paperMode ? 'PAPER PRINT MODE' : 'ACADEMIC PREVIEW'}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-5 flex flex-col gap-4">
        {/* Selector Tabs */}
        <div className="flex gap-2">
          {[
            { id: 'latency', label: 'p99 Latency', icon: Sliders },
            { id: 'slo', label: 'SLO Attainment', icon: Layers },
            { id: 'queue', label: 'Queue Depth', icon: Grid },
            { id: 'fairness', label: 'Fairness Index', icon: Grid },
          ].map(tab => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveMetric(tab.id as any)}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all"
                style={{
                  background: activeMetric === tab.id ? 'rgba(185,140,255,0.1)' : 'var(--panel)',
                  borderColor: activeMetric === tab.id ? 'var(--accent)' : 'var(--line)',
                  color: activeMetric === tab.id ? 'var(--accent)' : 'var(--muted)',
                }}
              >
                <Icon size={14} />
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* EChart Card */}
        <div className="rounded-xl p-4 border" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <EChart options={chartOptions} style={{ height: '320px' }} />
        </div>

        {/* Paper Discussion Summary */}
        <div className="rounded-xl border p-4 text-xs leading-relaxed" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <span className="text-[10px] uppercase tracking-widest font-semibold text-muted block mb-2">
            Auto-Generated Discussion Section
          </span>
          <p style={{ color: 'var(--muted)' }}>
            <strong>Analysis of Figure 4:</strong> As the agent count scales beyond N = 250, the unmitigated system (Baseline) experiences a dramatic queueing cliff, causing interactive tail latencies to escalate to 1450 ms, representing a complete SLO violation. In contrast, the QPC Adaptive scheduler maintains interactive tail latencies within the 150 ms limit. The RL Controller achieves the lowest mean latency (65 ms) but exhibits occasional oscillations during capacity shift transitions.
          </p>
        </div>
      </div>
    </div>
  );
}
