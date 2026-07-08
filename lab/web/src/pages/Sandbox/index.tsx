import React, { useState } from 'react';
import { useExperimentStore } from '../../store/experimentStore';
import { streamExperiment } from '../../services/experimentSocket';
import { EChart } from '../../components/common';
import { Play, RotateCcw, HelpCircle } from 'lucide-react';

export function Sandbox() {
  const [agents, setAgents] = useState(500);
  const [capacity, setCapacity] = useState(16);
  const [llmDelay, setLlmDelay] = useState(500);
  const [networkDelay, setNetworkDelay] = useState(20);
  const [packetLoss, setPacketLoss] = useState(1);
  const [wfqEnabled, setWfqEnabled] = useState(true);
  const [controllerType, setControllerType] = useState('Adaptive');

  const { activeExperiment, logs, status } = useExperimentStore();

  const handleRunSim = () => {
    // Run the sim-sweeps experiment
    streamExperiment('sim-sweeps');
  };

  const chartOptions = {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15, 19, 24, 0.9)',
      borderColor: 'var(--line)',
      textStyle: { color: 'var(--ink)' },
    },
    legend: {
      data: ['Baseline (No QoS)', 'QoS (SFQ + WFQ)', 'QPC Adaptive'],
      textStyle: { color: 'var(--muted)' },
    },
    xAxis: {
      type: 'category' as const,
      data: ['10', '50', '100', '500', '1000', '2000', '5000'],
      name: 'Agent Count',
      nameTextStyle: { color: 'var(--dim)' },
      axisLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--muted)' },
    },
    yAxis: {
      type: 'value',
      name: 'SLO Attainment (%)',
      min: 0,
      max: 100,
      nameTextStyle: { color: 'var(--dim)' },
      axisLine: { lineStyle: { color: 'var(--line)' } },
      splitLine: { lineStyle: { color: 'var(--line)' } },
      axisLabel: { color: 'var(--muted)' },
    },
    series: [
      {
        name: 'Baseline (No QoS)',
        data: [100, 95, 78, 34, 12, 5, 0],
        type: 'line',
        smooth: true,
        lineStyle: { color: 'var(--bad)', width: 2 },
        itemStyle: { color: 'var(--bad)' },
      },
      {
        name: 'QoS (SFQ + WFQ)',
        data: [100, 100, 96, 85, 70, 52, 28],
        type: 'line',
        smooth: true,
        lineStyle: { color: 'var(--batch)', width: 2 },
        itemStyle: { color: 'var(--batch)' },
      },
      {
        name: 'QPC Adaptive',
        data: [100, 100, 100, 98, 95, 91, 84],
        type: 'line',
        smooth: true,
        lineStyle: { color: 'var(--int)', width: 2.5 },
        itemStyle: { color: 'var(--int)' },
      },
    ],
  } as any;

  return (
    <div className="h-full flex flex-col overflow-hidden" style={{ color: 'var(--ink)' }}>
      {/* Top Header */}
      <div className="flex items-center gap-4 px-5 py-3 border-b shrink-0" style={{ borderColor: 'var(--line)' }}>
        <div>
          <h1 className="text-sm font-bold">Simulation Sandbox</h1>
          <p className="text-[10px]" style={{ color: 'var(--muted)' }}>
            Calibrated discrete-event twin (SimPy) — extrapolate beyond rig capabilities.
          </p>
        </div>
      </div>

      <div className="flex-1 flex gap-0 overflow-hidden">
        {/* Left Parameter Panel */}
        <div className="w-80 border-r overflow-y-auto p-4 shrink-0 flex flex-col gap-4" style={{ background: 'var(--panel)', borderColor: 'var(--line)' }}>
          <div className="flex items-center justify-between">
            <span className="text-[10px] uppercase tracking-widest font-semibold" style={{ color: 'var(--dim)' }}>
              Model Parameters
            </span>
            <div title="Parameters map to Calibrated DES (Gate G5)">
              <HelpCircle size={14} className="cursor-pointer" style={{ color: 'var(--dim)' }} />
            </div>
          </div>

          {/* Controls */}
          <div className="flex flex-col gap-4">
            {/* Agent Count */}
            <div className="flex flex-col gap-1">
              <div className="flex justify-between text-xs">
                <span style={{ color: 'var(--muted)' }}>Agent Count</span>
                <span className="font-semibold tabular-nums" style={{ color: 'var(--int)' }}>{agents}</span>
              </div>
              <input
                type="range" min="10" max="5000" step="10" value={agents}
                onChange={e => setAgents(Number(e.target.value))}
                className="w-full accent-green-400 h-1 rounded-full bg-[var(--line)] cursor-pointer"
                style={{ accentColor: 'var(--int)' }}
              />
            </div>

            {/* Backend Capacity */}
            <div className="flex flex-col gap-1">
              <div className="flex justify-between text-xs">
                <span style={{ color: 'var(--muted)' }}>Backend Capacity</span>
                <span className="font-semibold tabular-nums" style={{ color: 'var(--accent)' }}>{capacity} rps</span>
              </div>
              <input
                type="range" min="1" max="64" value={capacity}
                onChange={e => setCapacity(Number(e.target.value))}
                className="w-full h-1 rounded-full bg-[var(--line)] cursor-pointer"
                style={{ accentColor: 'var(--accent)' }}
              />
            </div>

            {/* LLM Delay */}
            <div className="flex flex-col gap-1">
              <div className="flex justify-between text-xs">
                <span style={{ color: 'var(--muted)' }}>LLM Inference Delay</span>
                <span className="font-semibold tabular-nums" style={{ color: 'var(--batch)' }}>{llmDelay} ms</span>
              </div>
              <input
                type="range" min="0" max="3000" step="50" value={llmDelay}
                onChange={e => setLlmDelay(Number(e.target.value))}
                className="w-full h-1 rounded-full bg-[var(--line)] cursor-pointer"
                style={{ accentColor: 'var(--batch)' }}
              />
            </div>

            {/* Network Delay */}
            <div className="flex flex-col gap-1">
              <div className="flex justify-between text-xs">
                <span style={{ color: 'var(--muted)' }}>Network Roundtrip</span>
                <span className="font-semibold tabular-nums" style={{ color: 'var(--muted)' }}>{networkDelay} ms</span>
              </div>
              <input
                type="range" min="0" max="200" value={networkDelay}
                onChange={e => setNetworkDelay(Number(e.target.value))}
                className="w-full h-1 rounded-full bg-[var(--line)] cursor-pointer"
              />
            </div>

            {/* Packet Loss */}
            <div className="flex flex-col gap-1">
              <div className="flex justify-between text-xs">
                <span style={{ color: 'var(--muted)' }}>Packet Loss Rate</span>
                <span className="font-semibold tabular-nums" style={{ color: 'var(--bad)' }}>{packetLoss}%</span>
              </div>
              <input
                type="range" min="0" max="20" value={packetLoss}
                onChange={e => setPacketLoss(Number(e.target.value))}
                className="w-full h-1 rounded-full bg-[var(--line)] cursor-pointer"
                style={{ accentColor: 'var(--bad)' }}
              />
            </div>

            {/* WFQ toggle */}
            <div className="flex items-center justify-between py-2 border-t border-b" style={{ borderColor: 'var(--line)' }}>
              <span className="text-xs" style={{ color: 'var(--muted)' }}>WFQ Scheduling</span>
              <button
                onClick={() => setWfqEnabled(!wfqEnabled)}
                className="px-2 py-0.5 rounded text-[10px] font-semibold transition-all"
                style={{
                  background: wfqEnabled ? 'var(--int)' : 'var(--line)',
                  color: wfqEnabled ? '#000' : 'var(--muted)',
                }}
              >
                {wfqEnabled ? 'ENABLED' : 'DISABLED'}
              </button>
            </div>

            {/* Controller Selector */}
            <div className="flex flex-col gap-1.5">
              <span className="text-[10px] uppercase tracking-widest font-semibold" style={{ color: 'var(--dim)' }}>
                QoS Policy / Controller
              </span>
              <div className="grid grid-cols-2 gap-1 text-[10px]">
                {['Static', 'Adaptive', 'RL', 'Predictive'].map(type => (
                  <button
                    key={type}
                    onClick={() => setControllerType(type)}
                    className="py-1 rounded font-medium border text-center transition-all"
                    style={{
                      background: controllerType === type ? 'rgba(185,140,255,0.1)' : 'transparent',
                      borderColor: controllerType === type ? 'var(--accent)' : 'var(--line2)',
                      color: controllerType === type ? 'var(--accent)' : 'var(--muted)',
                    }}
                  >
                    {type}
                  </button>
                ))}
              </div>
            </div>

            {/* Run Button */}
            <div className="flex gap-2 mt-2">
              <button
                onClick={handleRunSim}
                disabled={activeExperiment !== null}
                className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded text-xs font-bold transition-all disabled:opacity-40"
                style={{ background: 'var(--int)', color: '#000' }}
              >
                <Play size={13} fill="currentColor" /> Run Simulation
              </button>
            </div>
          </div>
        </div>

        {/* Right visualization column */}
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Chart Section */}
          <div className="p-4 border-b" style={{ borderColor: 'var(--line)', background: 'var(--panel2)' }}>
            <span className="text-[10px] uppercase tracking-widest font-semibold mb-3 block" style={{ color: 'var(--dim)' }}>
              Sweep Predictions (Calibrated Model vs Rig)
            </span>
            <div className="w-full overflow-hidden">
              <EChart options={chartOptions} style={{ height: '240px' }} />
            </div>
          </div>

          {/* Console Output */}
          <div className="flex-1 flex flex-col overflow-hidden">
            <div className="flex items-center justify-between px-4 py-2 border-b shrink-0" style={{ borderColor: 'var(--line)' }}>
              <span className="text-xs font-semibold" style={{ color: 'var(--dim)' }}>Simulation Output</span>
              <span className="text-[10px]" style={{ color: 'var(--dim)' }}>
                {activeExperiment === 'sim-sweeps' ? '● running' : 'idle'}
              </span>
            </div>
            <div className="flex-1 overflow-y-auto p-4 font-mono text-[11px] leading-relaxed" style={{ color: 'var(--int)', background: '#000' }}>
              {logs.length === 0 ? (
                <span style={{ color: 'var(--dim)' }}>
                  Click 'Run Simulation' to execute sim-sweeps on the Python SimPy engine and stream logs here.
                </span>
              ) : (
                logs.map((line, i) => <div key={i}>{line}</div>)
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
