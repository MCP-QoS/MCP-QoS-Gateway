import { getApiBaseUrl } from './backend';
import { Tier, BackendId, TraceSample, ResultSummary } from '../types';

const baseUrl = getApiBaseUrl();

async function post(path: string, body?: any) {
  const response = await fetch(`${baseUrl}${path}`, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`API Error: ${response.statusText}`);
  return response.json();
}

async function get(path: string) {
  const response = await fetch(`${baseUrl}${path}`);
  if (!response.ok) throw new Error(`API Error: ${response.statusText}`);
  return response.json();
}

export const api = {
  stack: {
    start: (qos: boolean, api_concurrency: number) => post('/api/stack/start', { qos, api_concurrency }),
    stop: () => post('/api/stack/stop'),
  },
  load: {
    start: (
      interactive: number,
      batch: number,
      background: number,
      opts?: { duration?: number; seed?: number; pattern?: 'steady' | 'ramp' | 'burst' },
    ) => post('/api/load/start', { interactive, batch, background, ...(opts ?? {}) }),
    stop: () => post('/api/load/stop'),
  },
  controller: {
    start: () => post('/api/controller/start'),
    stop: () => post('/api/controller/stop'),
  },
  control: {
    config: (qos_enabled?: boolean, weights?: Record<Tier, number>, caps?: Record<BackendId, number>) =>
      post('/api/control/config', { qos_enabled, weights, caps }),
  },
  inject: {
    capacity: (value: number) => post('/api/inject/capacity', { value }),
  },
  traces: {
    list: (n: number = 100): Promise<{ traces: TraceSample[] }> => get(`/api/traces?n=${n}`),
  },
  results: {
    list: (): Promise<{ results: ResultSummary[] }> => get('/api/results'),
  },
  figures: {
    list: (): Promise<{ figures: FigureInfo[]; stats_md: string }> => get('/api/figures'),
  },
  trust: {
    state: (limit = 100): Promise<TrustState> => get(`/api/trust/state?limit=${limit}`),
    scan: (body: ScanRequest): Promise<Scorecard> => post('/api/scan', body),
    servers: (): Promise<{ servers: GuardedServer[] }> => get('/api/mcp/servers'),
    connect: (body: ScanRequest): Promise<{ connected: GuardedServer; scorecard: Scorecard }> =>
      post('/api/mcp/connect', body),
    disconnect: (name: string): Promise<{ servers: GuardedServer[] }> =>
      post('/api/mcp/disconnect', { name }),
  },
  agents: {
    discover: (): Promise<{ agents: DiscoveredAgent[]; error?: string }> => get('/api/agents/discover'),
  },
  gateway: {
    upstreams: (): Promise<{ upstreams: Upstream[]; legacy_target: string | null; proxy_online?: boolean }> =>
      get('/api/gateway/upstreams'),
    connect: (body: ConnectRequest): Promise<{ upstream: Upstream; scorecard: Scorecard; error?: string }> =>
      post('/api/gateway/connect', body),
    disconnect: (id: string): Promise<{ disconnected: boolean; upstreams: Upstream[] }> =>
      post('/api/gateway/disconnect', { id }),
    rescan: (): Promise<{ events: RescanEvent[]; upstreams: Upstream[] }> =>
      post('/api/gateway/rescan'),
    sessions: (): Promise<{ n: number; recent: AgentSession[]; proxy_online?: boolean }> =>
      get('/api/gateway/sessions'),
    assignments: (): Promise<AssignmentState> => get('/api/gateway/assignments'),
    setAssignment: (agent: string, tool: string, tier: Tier | null): Promise<AssignmentState> =>
      post('/api/gateway/assignments', { agent, tool, tier }),
    setAssignmentConfig: (cfg: { enforce?: boolean; agent_defaults?: Record<string, Tier> }): Promise<AssignmentState> =>
      post('/api/gateway/assignments/config', cfg),
  },
};

export interface AssignmentState {
  enforce: boolean;
  bindings: Record<string, Record<string, Tier>>;
  agent_defaults: Record<string, Tier>;
  updated?: number;
  agents: string[];
  tools: string[];
  servers: { server: string; tools: string[] }[];
  proxy_online?: boolean;
}

export interface RescanEvent {
  server: string;
  change: string;
  detail: string;
}

export type Transport = 'http' | 'stdio';

export interface ConnectRequest {
  name?: string;
  transport: Transport;
  target: string;
}

export interface Upstream {
  id: string;
  name: string;
  transport: Transport;
  target: string;
  status: 'connecting' | 'ready' | 'quarantined' | 'failed';
  n_tools: number;
  tools: string[];
  grade: string | null;
  score: number | null;
  n_findings: number;
  detail: string;
  added_ts: number;
  drift?: boolean;
  last_scan_ts?: number;
}

export interface AgentSession {
  ts: number;
  client: string;
  version: string;
  tier: string;
  count?: number;
  first_seen?: number;
  last_seen?: number;
}

export interface DiscoveredServer {
  agent: string;
  scope: string;
  name: string;
  transport: 'stdio' | 'http' | 'sse';
  target: string;
  source_file: string;
}

export interface DiscoveredAgent {
  agent: string;
  config_path: string;
  installed: boolean;
  servers: DiscoveredServer[];
}

export type ScanSource = 'http' | 'stdio' | 'file';
export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info';

export interface ScanRequest {
  source: ScanSource;
  target: string;
  name?: string;
  pin?: boolean;
}

export interface Finding {
  code: string;
  severity: Severity;
  message: string;
  evidence: string;
  tool: string;
}

export interface Scorecard {
  server: string;
  grade: 'A' | 'B' | 'C' | 'D' | 'F';
  score: number;
  n_tools: number;
  transport: string;
  findings_by_severity: Partial<Record<Severity, number>>;
  findings: Finding[];
  summary: string;
  error?: string;
}

export interface GuardedServer {
  name: string;
  source: ScanSource;
  target: string;
  grade: string;
  score: number;
  n_tools: number;
  transport: string;
  summary: string;
  n_findings: number;
  added_ts: number;
}

export interface TrustDecision {
  ts?: number;
  action?: 'allow' | 'review' | 'block' | string;
  tool?: string;
  risk?: number | string;
  reason?: string;
  [k: string]: unknown;
}

export interface TrustState {
  trust_enabled: boolean;
  mode: string;
  n: number;
  blocked: number;
  reviewed: number;
  recent: TrustDecision[];
  proxy_online?: boolean;
}

export interface FigureInfo {
  name: string;
  png: string;
  pdf: string | null;
  mtime: number;
}
