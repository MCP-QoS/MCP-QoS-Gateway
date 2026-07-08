export type NodeKind = 'client_cluster' | 'pipeline_stage' | 'controller' | 'server' | 'backend' | 'modeled';

export interface TopologyNode {
  id: string;
  kind: NodeKind;
  label: string;
  sublabel?: string;
  backendId?: string;
  tier?: string;
  position: { x: number; y: number };
  live: boolean;
}

export interface TopologyEdge {
  id: string;
  source: string;
  target: string;
  type?: 'default' | 'control' | 'tap';
  animated?: boolean;
}

export interface Topology {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
}
