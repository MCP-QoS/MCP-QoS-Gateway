import React, { useState, useMemo } from 'react';
import {
  ReactFlow, Background, Controls,
  useNodesState, useEdgesState,
  BackgroundVariant, MarkerType,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';

import { TOPOLOGY_NODES, TOPOLOGY_EDGES } from './topology';
import { ClientClusterNode }  from './nodes/ClientClusterNode';
import { GatewayNode }        from './nodes/GatewayNode';
import { QosLayerNode }       from './nodes/QosLayerNode';
import { PipelineStageNode }  from './nodes/PipelineStageNode';
import { ControllerNode }     from './nodes/ControllerNode';
import { ServerNode }         from './nodes/ServerNode';
import { BackendNode }        from './nodes/BackendNode';
import { ModeledNode }        from './nodes/ModeledNode';
import { FlowEdge }           from './edges/FlowEdge';
import { TelemetryHUD }       from './overlays/TelemetryHUD';
import { ControllerBadge }    from './overlays/ControllerBadge';
import { Legend }             from './overlays/Legend';
import { NodeInspector }      from './overlays/NodeInspector';
import { Layers } from 'lucide-react';

const nodeTypes = {
  client_cluster:  ClientClusterNode,
  gateway:         GatewayNode,
  qos_layer:       QosLayerNode,
  pipeline_stage:  PipelineStageNode,
  controller:      ControllerNode,
  server:          ServerNode,
  backend:         BackendNode,
  modeled:         ModeledNode,
};

const edgeTypes = { flow: FlowEdge };

const TIER_COLOR: Record<string, string> = {
  interactive: 'var(--interactive)', batch: 'var(--batch)', background: 'var(--background-tier)',
};

const edgeStyle = {
  default: { stroke: 'var(--line2)',  strokeWidth: 1.5 },
  control: { stroke: 'var(--accent)', strokeWidth: 1,   strokeDasharray: '5 4', opacity: 0.4 },
  tap:     { stroke: 'var(--muted)',  strokeWidth: 1,   strokeDasharray: '3 3', opacity: 0.35 },
};

export function DigitalTwin() {
  const [qosCollapsed, setQosCollapsed] = useState(false);

  // Dynamic node transformations based on Collapsed states
  const filteredNodes = useMemo(() => {
    let baseNodes = TOPOLOGY_NODES.map(n => {
      const isLayer = n.id === 'qos_layer';
      return {
        id: n.id,
        type: n.kind,
        position: n.position,
        data: { ...n },
        draggable: !isLayer,
        selectable: !isLayer,
        zIndex: n.z ?? (isLayer ? 0 : 1),
        style: n.size ? { width: n.size.w, height: n.size.h } : undefined,
      };
    });

    if (qosCollapsed) {
      // Filter out Classifier, WFQ, Admission, Controller nodes
      baseNodes = baseNodes.filter(n =>
        !['classifier', 'wfq', 'admission', 'controller'].includes(n.id)
      );

      // Modify the QoS layer node to behave as a small collapsed active block
      baseNodes = baseNodes.map(n => {
        if (n.id === 'qos_layer') {
          return {
            ...n,
            draggable: true,
            selectable: true,
            position: { x: 520, y: 340 }, // centered
            data: { ...n.data, collapsed: true, label: 'QoS Pipeline' },
            style: undefined,
          };
        }
        return n;
      });
    }

    return baseNodes;
  }, [qosCollapsed]);

  // Dynamic edge routing transformations based on Collapsed states
  const filteredEdges = useMemo(() => {
    let baseEdges = TOPOLOGY_EDGES.map(e => {
      const type = (e.type ?? 'default') as 'default' | 'control' | 'tap';
      const style = edgeStyle[type];
      const isFlow = type === 'default' && (e.animated ?? false);
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle: e.sourceHandle,
        targetHandle: e.targetHandle,
        type: isFlow ? 'flow' : undefined,
        animated: !isFlow && (e.animated ?? false),
        style,
        data: isFlow ? { color: e.tier ? TIER_COLOR[e.tier] : 'var(--accent)' } : undefined,
        markerEnd: type === 'default' && !isFlow ? {
          type: MarkerType.ArrowClosed,
          color: style.stroke,
          width: 10,
          height: 10,
        } : undefined,
      };
    });

    if (qosCollapsed) {
      // Filter out internal pipeline edges
      baseEdges = baseEdges.filter(e =>
        !['e-gw-cls', 'e-cls-wfq', 'e-wfq-adm', 'e-ctrl-wfq', 'e-ctrl-adm', 'e-adm-ctrl'].includes(e.id)
      );

      // Route ingress / egress through collapsed qos_layer
      baseEdges = baseEdges.map(e => {
        if (e.id === 'e-adm-srv') {
          return { ...e, source: 'qos_layer', sourceHandle: undefined };
        }
        return e;
      });

      // Route gateway to qos_layer
      baseEdges.push({
        id: 'e-gw-qos',
        source: 'gateway',
        target: 'qos_layer',
        type: undefined,
        animated: false,
        style: edgeStyle.default,
        data: undefined,
        markerEnd: { type: MarkerType.ArrowClosed, color: edgeStyle.default.stroke, width: 10, height: 10 },
      } as any);
    }

    return baseEdges;
  }, [qosCollapsed]);

  return (
    <div className="relative w-full h-full overflow-hidden">
      <ReactFlow
        nodes={filteredNodes}
        edges={filteredEdges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        // Reserve the top-right strip for the floating TelemetryHUD (~210px wide) so no
        // node ever renders behind it — the fit is locked clear of the overlay.
        fitViewOptions={{ padding: { top: '28px', right: '236px', bottom: '28px', left: '28px' }, minZoom: 0.2, maxZoom: 1.1 }}
        minZoom={0.2}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        style={{ background: 'var(--bg)' }}
      >
        <Background
          variant={BackgroundVariant.Dots}
          gap={46}
          size={1}
          color="var(--line)"
        />
        <Controls
          style={{
            background: 'var(--panel)',
            border: '1px solid var(--line2)',
            borderRadius: 8,
          }}
        />
      </ReactFlow>

      {/* Floating Control Panel (Top Left) */}
      <div className="absolute top-2.5 left-2.5 flex gap-2 z-10 text-xs">
        <button
          onClick={() => setQosCollapsed(!qosCollapsed)}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-semibold transition-all ${
            qosCollapsed ? 'bg-controller/20 text-controller border-controller/40' : 'bg-black/40 text-muted border-border hover:bg-white/5'
          }`}
        >
          <Layers size={13} /> {qosCollapsed ? 'Expand QoS Pipeline' : 'Collapse QoS Layer'}
        </button>
      </div>

      {/* Floating overlays */}
      <TelemetryHUD />
      <ControllerBadge />
      <Legend />
      <NodeInspector />
    </div>
  );
}
