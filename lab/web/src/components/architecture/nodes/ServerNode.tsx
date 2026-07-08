import React from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore';
import { useUIStore, UIState } from '../../../store/uiStore';
import { Server } from 'lucide-react';

interface ServerData {
  label: string;
  sublabel?: string;
  live: boolean;
  [key: string]: unknown;
}

export function ServerNode({ data, id }: NodeProps) {
  const d = data as ServerData;
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame);
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget);

  const totalRps = frame?.state
    ? Object.values(frame.state.per_tier).reduce((a, t) => a + t.rate_rps, 0)
    : 0;

  // Modeled metrics to make nodes look like live microservices
  const activeConn = totalRps > 0 ? Math.round(totalRps * 1.8) : 0;
  const cpuLoad = totalRps > 0 ? Math.min(99, Math.round(totalRps * 5 + 12)) : 4;
  const memoryLoad = totalRps > 0 ? Math.min(90, Math.round(35 + totalRps * 0.8)) : 18;

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="flex flex-col gap-1.5 p-3 rounded-xl cursor-pointer select-none text-[10px]"
      style={{
        background: 'var(--panel2)',
        border: '1.5px solid var(--line2)',
        minWidth: 140,
        boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
        fontFamily: 'var(--font-sans)',
      }}
    >
      <div className="flex items-center gap-1.5 pb-1 border-b border-gray-900">
        <Server size={12} className="text-gray-400" />
        <span className="font-bold text-gray-200 tracking-wide">{d.label}</span>
      </div>

      <div className="flex flex-col gap-1 text-[9px] font-mono text-gray-400">
        <div className="flex justify-between">
          <span>Active Connections</span>
          <span className="text-gray-200 font-semibold">{activeConn}</span>
        </div>
        <div className="flex justify-between">
          <span>Throughput</span>
          <span className="text-purple-400 font-semibold">{totalRps.toFixed(1)} rps</span>
        </div>
        <div className="flex justify-between">
          <span>CPU / Mem</span>
          <span className="text-gray-300 font-semibold">{cpuLoad}% / {memoryLoad}%</span>
        </div>
      </div>

      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
}
