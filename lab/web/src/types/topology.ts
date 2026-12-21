export type NodeKind =
  | 'client_cluster'
  | 'gateway'
  | 'qos_layer'      // the container that groups the QoS stages — the protagonist
  | 'pipeline_stage'
  | 'controller'
  | 'server'         // the MCP runtime (downstream of QoS, not the star)
  | 'backend'        // a tool / shared backend
  | 'modeled';

export interface TopologyNode {
  id: string;
  kind: NodeKind;
  label: string;
  sublabel?: string;
  backendId?: string;
  tier?: string;
  role?: string;               // tool subtype for per-tool personality (db | api | fs | …)
  position: { x: number; y: number };
  size?: { w: number; h: number };  // for container / layer nodes
  z?: number;                  // stacking; the QoS layer sits behind its stages
  live: boolean;
}

export interface TopologyEdge {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string;
  targetHandle?: string;
  type?: 'default' | 'control' | 'tap';
  animated?: boolean;
  tier?: string;               // colours the flowing packets
}

export interface Topology {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
}
