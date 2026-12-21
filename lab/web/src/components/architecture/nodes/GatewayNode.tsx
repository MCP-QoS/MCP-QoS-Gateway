import React from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { useTelemetryStore, TelemetryState } from '../../../store/telemetryStore';
import { useUIStore, UIState } from '../../../store/uiStore';
import { useGatewayStatus } from '../../../lib/useGatewayStatus';
import { ShieldCheck, ShieldAlert } from 'lucide-react';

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
  const gw = useGatewayStatus();

  const totalRps = frame?.state
    ? Object.values(frame.state.per_tier).reduce((a, t) => a + t.rate_rps, 0)
    : 0;

  // Real gateway state: registered servers, their aggregated tools, and agent handshakes.
  // Falls back to the reference server's 5 tools when nothing is registered (legacy mode).
  const nServers = gw.ready.length;
  const nTools = nServers > 0 ? gw.tools : 5;
  const allVerified = nServers > 0 && gw.servers.every(s => s.status !== 'failed');
  const anyRisk = gw.servers.some(s => s.status === 'quarantined' || (s.grade && ['D', 'F'].includes(s.grade)));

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
          <span>Agent Sessions</span>
          <span className="text-controller font-semibold">
            {gw.sessions > 0 ? `${gw.sessions} seen` : (totalRps > 0 ? 'active' : '0 idle')}
          </span>
        </div>
        <div className="flex justify-between">
          <span>Tool Registry</span>
          <span className="text-text">
            {nTools} tools{nServers > 0 ? ` · ${nServers} server${nServers === 1 ? '' : 's'}` : ''}
          </span>
        </div>
        <div className="flex justify-between">
          <span>Trust Posture</span>
          {anyRisk ? (
            <span className="text-hot flex items-center gap-0.5"><ShieldAlert size={10} /> Flagged</span>
          ) : (
            <span className="text-interactive flex items-center gap-0.5">
              <ShieldCheck size={10} /> {allVerified ? 'Scanned' : 'Verified'}
            </span>
          )}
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
