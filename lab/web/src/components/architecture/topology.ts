import { TopologyNode, TopologyEdge, Topology } from '../../types/topology'

export const TOPOLOGY_NODES: TopologyNode[] = [
  // Client clusters (left)
  { id: 'interactive', kind: 'client_cluster', label: 'Interactive', sublabel: 'Claude · Cursor · VS Code', tier: 'interactive', position: { x: 60, y: 100 }, live: true },
  { id: 'batch',       kind: 'client_cluster', label: 'Batch',       sublabel: 'CI · workers',              tier: 'batch',       position: { x: 60, y: 300 }, live: true },
  { id: 'background',  kind: 'client_cluster', label: 'Background',  sublabel: 'cron · scrapers',           tier: 'background',  position: { x: 60, y: 490 }, live: true },

  // Pipeline stages (centre)
  { id: 'classifier', kind: 'pipeline_stage', label: 'Classifier', position: { x: 320, y: 170 }, live: true },
  { id: 'wfq',        kind: 'pipeline_stage', label: 'WFQ',        position: { x: 320, y: 310 }, live: true },
  { id: 'admission',  kind: 'pipeline_stage', label: 'Admission',  position: { x: 320, y: 450 }, live: true },

  // Controller (below admission)
  { id: 'controller', kind: 'controller', label: 'Controller', sublabel: 'QPC / MPC', position: { x: 320, y: 590 }, live: true },

  // MCP Server
  { id: 'mcp_server', kind: 'server', label: 'Python MCP', sublabel: 'pg · 5 tools', position: { x: 580, y: 270 }, live: true },

  // Backends (right)
  { id: 'postgres',     kind: 'backend', label: 'Postgres',      backendId: 'postgres',     position: { x: 840, y: 140 }, live: true },
  { id: 'external_api', kind: 'backend', label: 'external_api',  backendId: 'external_api', position: { x: 840, y: 300 }, live: true },
  { id: 'fs',           kind: 'backend', label: 'filesystem',    backendId: 'fs',           position: { x: 840, y: 440 }, live: true },

  // Modeled (dimmed)
  { id: 'redis',    kind: 'modeled', label: 'Redis',    position: { x: 840, y: 560 }, live: false },
]

export const TOPOLOGY_EDGES: TopologyEdge[] = [
  // Clients → Classifier
  { id: 'e-int-cls',  source: 'interactive', target: 'classifier', type: 'default', animated: true },
  { id: 'e-bat-cls',  source: 'batch',       target: 'classifier', type: 'default', animated: true },
  { id: 'e-bgt-cls',  source: 'background',  target: 'classifier', type: 'default', animated: true },

  // Pipeline chain
  { id: 'e-cls-wfq',  source: 'classifier', target: 'wfq',       type: 'default', animated: true },
  { id: 'e-wfq-adm',  source: 'wfq',        target: 'admission', type: 'default', animated: true },

  // Admission → Server
  { id: 'e-adm-srv',  source: 'admission',  target: 'mcp_server', type: 'default', animated: true },

  // Server → Backends
  { id: 'e-srv-pg',   source: 'mcp_server', target: 'postgres',     type: 'default', animated: true },
  { id: 'e-srv-api',  source: 'mcp_server', target: 'external_api', type: 'default', animated: true },
  { id: 'e-srv-fs',   source: 'mcp_server', target: 'fs',           type: 'default', animated: true },

  // Controller control edges (dashed)
  { id: 'e-ctrl-wfq', source: 'controller', target: 'wfq',       type: 'control' },
  { id: 'e-ctrl-adm', source: 'controller', target: 'admission', type: 'control' },

  // Tap: admission → controller
  { id: 'e-adm-ctrl', source: 'admission', target: 'controller', type: 'tap' },
]

export const TOPOLOGY: Topology = {
  nodes: TOPOLOGY_NODES,
  edges: TOPOLOGY_EDGES,
}
