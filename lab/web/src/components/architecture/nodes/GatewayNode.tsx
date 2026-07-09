import React from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore';
import { useUIStore, UIState } from '../../../store/uiStore';
import { ShieldCheck } from 'lucide-react';

interface GatewayData {
  label: string;
  sublabel?: string;
  live: boolean;
  [key: string]: unknown;
}

export function GatewayNode({ data, id }: NodeProps) {
  const d = data as GatewayData;
  const frame = useTelemetryStore((s: TelemetryState) => s.latestFrame);
  const setInspectorTarget = useUIStore((s: UIState) => s.setInspectorTarget);

  const totalRps = frame?.state
    ? Object.values(frame.state.per_tier).reduce((a, t) => a + t.rate_rps, 0)
    : 0;

  return (
    <div
      onClick={() => setInspectorTarget(id)}
      className="flex flex-col gap-1.5 p-3 rounded-xl cursor-pointer select-none text-[10px] w-48 shadow-lg"
      style={{
        background: 'linear-gradient(180deg, rgb(var(--controller-rgb) / 0.12), var(--panel2))',
        border: '1.5px solid var(--accent)',
        boxShadow: '0 0 18px rgb(var(--controller-rgb) / 0.18)',
        fontFamily: 'var(--font-sans)',
      }}
    >
      <div className="flex items-center gap-1.5 pb-1 border-b border-border justify-between">
        <div className="flex items-center gap-1.5">
          <img src="/logo.png" alt="MCP-QoS" className="w-4 h-4 rounded shrink-0 object-cover" />
          <span className="font-bold text-text tracking-wide">{d.label}</span>
        </div>
        <span className="text-[8px] px-1 bg-controller/20 text-controller rounded font-semibold font-mono">GATEWAY</span>
      </div>

      <div className="flex flex-col gap-1 text-[9px] font-mono text-muted">
        <div className="flex justify-between">
          <span>JSON-RPC Sessions</span>
          <span className="text-controller font-semibold">{totalRps > 0 ? '12 Active' : '0 Idle'}</span>
        </div>
        <div className="flex justify-between">
          <span>Tool Registry</span>
          <span className="text-text">5 tools registered</span>
        </div>
        <div className="flex justify-between">
          <span>Auth & Registry</span>
          <span className="text-interactive flex items-center gap-0.5">
            <ShieldCheck size={10} /> Verified
          </span>
        </div>
        <div className="flex justify-between">
          <span>Telemetry Stream</span>
          <span className="text-interactive font-semibold animate-pulse">{totalRps > 0 ? '2 Hz' : '0 Hz'}</span>
        </div>
      </div>

      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
}
