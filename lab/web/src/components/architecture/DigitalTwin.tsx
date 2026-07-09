import React, { useCallback, useMemo } from 'react'
import {
  ReactFlow, Background, Controls, MiniMap,
  useNodesState, useEdgesState,
  BackgroundVariant, MarkerType,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'

import { TOPOLOGY_NODES, TOPOLOGY_EDGES } from './topology'
import { ClientClusterNode }  from './nodes/ClientClusterNode'
import { GatewayNode }        from './nodes/GatewayNode'
import { QosLayerNode }       from './nodes/QosLayerNode'
import { PipelineStageNode }  from './nodes/PipelineStageNode'
import { ControllerNode }     from './nodes/ControllerNode'
import { ServerNode }         from './nodes/ServerNode'
import { BackendNode }        from './nodes/BackendNode'
import { ModeledNode }        from './nodes/ModeledNode'
import { FlowEdge }           from './edges/FlowEdge'
import { TelemetryHUD }       from './overlays/TelemetryHUD'
import { ControllerBadge }    from './overlays/ControllerBadge'
import { Legend }             from './overlays/Legend'
import { NodeInspector }      from './overlays/NodeInspector'

const nodeTypes = {
  client_cluster:  ClientClusterNode,
  gateway:         GatewayNode,
  qos_layer:       QosLayerNode,
  pipeline_stage:  PipelineStageNode,
  controller:      ControllerNode,
  server:          ServerNode,
  backend:         BackendNode,
  modeled:         ModeledNode,
}

const edgeTypes = { flow: FlowEdge }

const TIER_COLOR: Record<string, string> = {
  interactive: '#4ee39b', batch: '#54a6ff', background: '#98a2b3',
}

const edgeStyle = {
  default: { stroke: 'var(--line2)',  strokeWidth: 1.5 },
  control: { stroke: 'var(--accent)', strokeWidth: 1,   strokeDasharray: '5 4', opacity: 0.4 },
  tap:     { stroke: 'var(--muted)',  strokeWidth: 1,   strokeDasharray: '3 3', opacity: 0.35 },
}

function makeRFNodes() {
  // The QoS-layer container is a non-interactive backdrop (low z, clicks pass through);
  // every other node sits above it and stays draggable.
  return TOPOLOGY_NODES.map(n => {
    const isLayer = n.kind === 'qos_layer'
    return {
      id: n.id,
      type: n.kind,
      position: n.position,
      data: { ...n },
      draggable: !isLayer,
      selectable: !isLayer,
      zIndex: n.z ?? (isLayer ? 0 : 1),
      style: n.size ? { width: n.size.w, height: n.size.h } : undefined,
    }
  })
}

function makeRFEdges() {
  return TOPOLOGY_EDGES.map(e => {
    const type = (e.type ?? 'default') as 'default' | 'control' | 'tap'
    const style = edgeStyle[type]
    // default + animated → the custom FlowEdge with travelling packets, coloured by tier.
    const isFlow = type === 'default' && (e.animated ?? false)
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
    }
  })
}

export function DigitalTwin() {
  const [nodes, , onNodesChange] = useNodesState(useMemo(() => makeRFNodes(), []))
  const [edges, , onEdgesChange] = useEdgesState(useMemo(() => makeRFEdges(), []))

  return (
    <div className="relative w-full h-full overflow-hidden">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={{ padding: 0.14, maxZoom: 1 }}
        minZoom={0.3}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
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
        <MiniMap
          style={{
            background: 'var(--panel2)',
            border: '1px solid var(--line2)',
          }}
          nodeColor={() => 'var(--line2)'}
          maskColor="rgba(8,10,14,0.7)"
        />
      </ReactFlow>

      {/* Floating overlays */}
      <TelemetryHUD />
      <ControllerBadge />
      <Legend />
      <NodeInspector />
    </div>
  )
}
