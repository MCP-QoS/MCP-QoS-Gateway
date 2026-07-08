import React from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore';
import { useUIStore, UIState } from '../../../store/uiStore';
import { HeatRing } from '../viz/HeatRing';
import { QueueStack } from '../viz/QueueStack';
import { useHeat } from '../../../theme/heat';
import { Server, Database } from 'lucide-react';

interface BackendData {
  label: string;
  backendId: string;
  live: boolean;
  [key: string]: unknown;
}

export function BackendNode({ data, id }: NodeProps) {
  const d = data as BackendData;
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame);
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget);

  const bstat = frame?.state?.per_backend[d.backendId];
  const gate = frame?.state?.config?.gates[d.backendId];

  const utilization = gate ? gate.in_flight / Math.max(gate.capacity, 1) : 0;
  const heatColor = useHeat(utilization);

  // Modeled metrics to make nodes look like live microservices
  const activeRequests = gate?.in_flight ?? 0;
  const queueLength = gate?.waiting ?? 0;
  const maxCapacity = gate?.capacity ?? 8;
  const cpuLoad = Math.min(99, Math.round(utilization * 80 + (activeRequests > 0 ? 15 : 5)));
  const memoryLoad = Math.min(95, Math.round(45 + activeRequests * 2.5));

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="flex flex-col gap-1.5 p-3 rounded-xl cursor-pointer select-none text-[10px]"
      style={{
        background: 'var(--panel2)',
        border: `1.5px solid ${heatColor}55`,
        minWidth: 140,
        boxShadow: utilization > 0.6 ? `0 0 16px ${heatColor}22` : '0 4px 12px rgba(0,0,0,0.15)',
        fontFamily: 'var(--font-sans)',
      }}
    >
      <div className="flex items-center justify-between pb-1 border-b border-gray-900">
        <div className="flex items-center gap-1.5">
          <Database size={12} className="text-gray-400" />
          <span className="font-bold text-gray-200 tracking-wide">{d.label}</span>
        </div>
        <HeatRing utilization={utilization} color={heatColor} size={8} />
      </div>

      <div className="flex flex-col gap-1 text-[9px] font-mono text-gray-400">
        <div className="flex justify-between">
          <span>Active Reqs</span>
          <span className="text-gray-200 font-semibold">{activeRequests} / {maxCapacity}</span>
        </div>
        <div className="flex justify-between">
          <span>Queue Length</span>
          <span className={queueLength > 0 ? 'text-amber-400 font-semibold' : 'text-gray-500'}>{queueLength}</span>
        </div>
        <div className="flex justify-between">
          <span>CPU / Mem</span>
          <span className="text-gray-300 font-semibold">{cpuLoad}% / {memoryLoad}%</span>
        </div>
      </div>

      {gate && gate.waiting > 0 && <QueueStack waiting={gate.waiting} />}
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
    </div>
  );
}
