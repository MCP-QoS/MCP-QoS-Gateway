import { TopologyNode, TopologyEdge, Topology } from '../../types/topology'

// The visual story is the research contribution: clients → MCP-QoS Gateway →
// [ MCP-QoS LAYER: Classifier → WFQ → Admission, steered by the Adaptive Controller ] →
// MCP Runtime → Tools. The QoS layer is the protagonist (centre, boxed, glowing); the
// Python runtime is downstream plumbing, not the star.

export const TOPOLOGY_NODES: TopologyNode[] = [
  // ── MCP clients (left) ───────────────────────────────────────────────
  { id: 'interactive', kind: 'client_cluster', label: 'Interactive', sublabel: 'Claude Desktop · Cursor · VS Code', tier: 'interactive', position: { x: 20, y: 160 }, live: true },
  { id: 'batch',       kind: 'client_cluster', label: 'Batch',       sublabel: 'OpenAI SDK · CI workers',           tier: 'batch',       position: { x: 20, y: 340 }, live: true },
  { id: 'background',  kind: 'client_cluster', label: 'Background',  sublabel: 'Continue · Goose · cron',           tier: 'background',  position: { x: 20, y: 520 }, live: true },

  // ── MCP-QoS Gateway (ingress = the proxy) ────────────────────────────
  { id: 'gateway', kind: 'gateway', label: 'MCP-QoS Gateway', sublabel: 'ingress · JSON-RPC', position: { x: 260, y: 350 }, live: true },

  // ── the QoS LAYER container (the protagonist) ────────────────────────
  { id: 'qos_layer', kind: 'qos_layer', label: 'MCP-QoS LAYER', position: { x: 470, y: 110 }, size: { w: 230, h: 560 }, z: 0, live: true },

  //    QoS stages (inside the container, above it)
  { id: 'classifier', kind: 'pipeline_stage', label: 'Classifier', sublabel: 'tier · cost · effect', position: { x: 520, y: 165 }, z: 2, live: true },
  { id: 'wfq',        kind: 'pipeline_stage', label: 'WFQ',        sublabel: 'weighted fair queue', position: { x: 520, y: 300 }, z: 2, live: true },
  { id: 'admission',  kind: 'pipeline_stage', label: 'Admission',  sublabel: 'per-backend gate',    position: { x: 520, y: 435 }, z: 2, live: true },
  { id: 'controller', kind: 'controller',     label: 'Adaptive Controller', sublabel: 'QPC · RH-opt', position: { x: 492, y: 548 }, z: 2, live: true },

  // ── MCP runtime (downstream) ─────────────────────────────────────────
  { id: 'mcp_server', kind: 'server', label: 'MCP Runtime', sublabel: 'Python · stateless', position: { x: 790, y: 350 }, live: true },

  // ── Tools / shared backends (right, one tidy column) ─────────────────
  { id: 'postgres',     kind: 'backend', label: 'PostgreSQL',   backendId: 'postgres',     role: 'db',  position: { x: 1010, y: 210 }, live: true },
  { id: 'external_api', kind: 'backend', label: 'External API',  backendId: 'external_api', role: 'api', position: { x: 1010, y: 370 }, live: true },
  { id: 'fs',           kind: 'backend', label: 'Filesystem',    backendId: 'fs',           role: 'fs',  position: { x: 1010, y: 530 }, live: true },
  { id: 'redis',        kind: 'modeled', label: 'Redis',  role: 'kv',  position: { x: 1010, y: 670 }, live: false },
]

export const TOPOLOGY_EDGES: TopologyEdge[] = [
  // clients → gateway (packets coloured by tier)
  { id: 'e-int-gw', source: 'interactive', target: 'gateway', type: 'default', animated: true, tier: 'interactive' },
  { id: 'e-bat-gw', source: 'batch',       target: 'gateway', type: 'default', animated: true, tier: 'batch' },
  { id: 'e-bgt-gw', source: 'background',  target: 'gateway', type: 'default', animated: true, tier: 'background' },

  // gateway → QoS stages, flowing straight DOWN the pipeline (bottom → top handles)
  { id: 'e-gw-cls',  source: 'gateway',    target: 'classifier', targetHandle: 'in',     type: 'default', animated: true },
  { id: 'e-cls-wfq', source: 'classifier', target: 'wfq',        sourceHandle: 'bottom', targetHandle: 'top-in', type: 'default', animated: true },
  { id: 'e-wfq-adm', source: 'wfq',        target: 'admission',  sourceHandle: 'bottom', targetHandle: 'top-in', type: 'default', animated: true },

  // admission → runtime → tools
  { id: 'e-adm-srv',  source: 'admission',  sourceHandle: 'out', target: 'mcp_server',   type: 'default', animated: true },
  { id: 'e-srv-pg',   source: 'mcp_server', target: 'postgres',     type: 'default', animated: true },
  { id: 'e-srv-api',  source: 'mcp_server', target: 'external_api', type: 'default', animated: true },
  { id: 'e-srv-fs',   source: 'mcp_server', target: 'fs',           type: 'default', animated: true },
  { id: 'e-srv-redis',  source: 'mcp_server', target: 'redis',  type: 'default' },

  // Adaptive Controller steers WFQ + Admission (control), tapping Admission's telemetry
  { id: 'e-ctrl-wfq', source: 'controller', sourceHandle: 'top', target: 'wfq',       targetHandle: 'in', type: 'control' },
  { id: 'e-ctrl-adm', source: 'controller', sourceHandle: 'top', target: 'admission', targetHandle: 'in', type: 'control' },
  { id: 'e-adm-ctrl', source: 'admission',  sourceHandle: 'bottom', target: 'controller', targetHandle: 'ttarget', type: 'tap' },
]

export const TOPOLOGY: Topology = {
  nodes: TOPOLOGY_NODES,
  edges: TOPOLOGY_EDGES,
}
