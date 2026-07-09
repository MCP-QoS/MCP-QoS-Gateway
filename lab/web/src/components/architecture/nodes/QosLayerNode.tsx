import React from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import { ShieldCheck } from 'lucide-react';

interface QosLayerData {
  label: string;
  size?: { w: number; h: number };
  collapsed?: boolean;
  [key: string]: unknown;
}

export function QosLayerNode({ data }: NodeProps) {
  const d = data as QosLayerData;
  const isCollapsed = d.collapsed ?? false;
  
  const w = isCollapsed ? 140 : (d.size?.w ?? 250);
  const h = isCollapsed ? 70 : (d.size?.h ?? 540);

  return (
    <div
      style={{
        width: w,
        height: h,
        borderRadius: 14,
        border: '1.5px solid rgb(var(--controller-rgb) / 0.45)',
        background: isCollapsed
          ? 'var(--panel2)'
          : 'radial-gradient(120% 90% at 50% 0%, rgb(var(--controller-rgb) / 0.10), rgb(var(--controller-rgb) / 0.02) 60%, transparent)',
        boxShadow: isCollapsed
          ? '0 4px 12px rgba(0,0,0,0.2)'
          : '0 0 40px rgb(var(--controller-rgb) / 0.10), inset 0 0 40px rgb(var(--controller-rgb) / 0.04)',
        position: 'relative',
        cursor: isCollapsed ? 'pointer' : 'default',
      }}
    >
      {isCollapsed ? (
        <div className="flex flex-col gap-1 p-3 text-[10px]">
          <div className="flex items-center gap-1.5 justify-between">
            <span className="font-bold text-text uppercase tracking-wider">{d.label}</span>
          </div>
          <div className="flex items-center gap-1 text-interactive mt-1 font-mono text-[9px]">
            <ShieldCheck size={12} />
            <span>QoS ACTIVE</span>
          </div>
          <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
          <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
        </div>
      ) : (
        <>
          <span
            style={{
              position: 'absolute',
              top: 12,
              left: 14,
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.18em',
              color: 'var(--accent)',
              textTransform: 'uppercase',
            }}
          >
            {d.label}
          </span>
          <span
            style={{
              position: 'absolute',
              bottom: 12,
              right: 14,
              fontSize: 9,
              letterSpacing: '0.1em',
              color: 'var(--dim)',
            }}
          >
            C-A · C-C · C-D
          </span>
        </>
      )}
    </div>
  );
}
