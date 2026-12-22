// Typed client for the gateway's management API. Every value the console shows comes from here.

export type Tier = 'interactive' | 'batch' | 'background'
export const TIERS: Tier[] = ['interactive', 'batch', 'background']

export interface Health {
  status: string; target: string; qos_enabled: boolean; token_bucket: boolean; trust_enabled: boolean
  protocol_versions: { modern: string[]; legacy: string[] }
}
export interface TierStats {
  n: number; rate_rps: number; ok_frac: number; mean_ms: number
  p50_ms: number; p95_ms: number; p99_ms: number; mean_queue_ms: number
}
export interface BackendStats {
  n: number; rate_rps: number; mean_server_ms: number; p10_server_ms: number
  min_server_ms: number; mean_exec_ms: number; mean_queue_ms: number
}
export interface Gate { capacity: number; in_flight: number; waiting: number }
export interface State {
  config: { qos_enabled: boolean; weights: Record<string, number>; gates: Record<string, Gate> }
  window_s: number
  per_tier: Partial<Record<Tier, TierStats>>
  per_backend: Record<string, BackendStats>
  mix: Record<string, Record<string, number>>
}

export interface UpstreamAuthSummary {
  auth_type: 'none' | 'bearer' | 'headers' | 'oauth2'
  configured: boolean
  status: string
  has_secret: boolean
  env_refs?: string[]
  missing_env?: string[]
  header_names?: string[]
  oauth?: {
    grant_type?: string
    client_id?: string | null
    scopes?: string[]
    expires_at?: number | null
    has_refresh_token?: boolean
    authorization_endpoint?: string | null
    token_endpoint?: string | null
  }
}

export interface Upstream {
  id: string; name: string; transport: 'http' | 'stdio'; target: string; status: string
  n_tools: number; tools: string[]; grade: string | null; score: number | null; n_findings: number
  detail: string | null; added_ts: number; last_scan_ts: number | null; drift: unknown
  auth?: UpstreamAuthSummary
}
export interface Session {
  client: string; version: string; tier?: string; first_seen?: number; last_seen?: number
  count?: number; verified?: boolean; protocol_version?: string | null; [k: string]: unknown
}
export interface Assignments {
  enforce: boolean; bindings: Record<string, Record<string, Tier>>
  agent_defaults: Record<string, Tier>; updated: number | null
  agents: string[]; tools: string[]; servers: { server: string; tools: string[] }[]
}
export interface Call {
  ts: number; agent: string; identity_verified?: boolean; tool: string; tier: Tier
  backend: string; upstream: string | null
  total_ms: number; queue_ms: number; exec_ms: number; server_exec_ms?: number
  ok: boolean; status: number; error: string | null
  trace_id?: string | null; parent_span_id?: string | null; span_id?: string | null
  session_id?: string | null; protocol_era?: string | null
  cost_class?: string | null; effect_class?: string | null; policy_source?: string | null
}
export interface GatewayEvent { ts: number; event: string; repeat_count?: number; [k: string]: unknown }
export interface TrustState {
  trust_enabled: boolean; mode: string; n: number; blocked: number; reviewed: number
  recent: (GatewayEvent & { tool?: string; risk?: string; score?: number; action?: string; signals?: string[] })[]
}

export interface PolicyEntry {
  backend_id?: string; admission_cap?: number; default_tier?: Tier
  cost_class?: 'S' | 'M' | 'L'; effect_class?: 'READ' | 'WRITE' | 'EXTERNAL'
  queue_policy?: 'wfq'; dedup_eligible?: boolean
}
export interface PoliciesSnapshot {
  upstreams: Record<string, PolicyEntry>
  tools: Record<string, PolicyEntry>
  updated: number
  effective_caps: Record<string, number>
  gates: Record<string, Gate>
  upstreams_list?: Upstream[]
}

export interface AgentTokenMeta {
  id: string; label: string; prefix: string
  created_ts: number; expires_at: number | null; revoked_at: number | null
  last_used_ts: number | null; active: boolean
}
export interface AgentRecord {
  agent_id: string; description: string; default_tier: Tier | null
  created_ts: number; active_tokens: number; tokens: AgentTokenMeta[]
}
export interface AgentsSnapshot {
  require_auth: boolean; env_auth_enabled: boolean
  agents: AgentRecord[]; assignments: Assignments; sessions: Session[]
}
export interface MintedToken {
  agent_id: string; token_id: string; label: string; prefix: string
  expires_at: number | null; token: string
}

export interface OnboardingInfo {
  mcp_url: string
  mcp_token_required: boolean
  agent_auth_enabled: boolean
  require_agent_auth: boolean
  registered_agents: string[]
  sessions: Session[]
  protocol_versions: { modern: string[]; legacy: string[] }
  capabilities_matrix: Record<string, { supported: boolean; multi_upstream: boolean; note: string }>
}

export interface CatalogTool {
  name: string; real_name: string; upstream: string | null; description: string
  inputSchema: Record<string, unknown>; annotations: Record<string, unknown>
  classification: { backend_id: string; cost_class: string; effect_class: string; default_tier: Tier; policy_source: string }
  upstream_grade: string | null
  findings: Finding[]
}

export interface AlertRule {
  interactive_p95_ms: number; interactive_p99_ms: number; max_queue_wait_ms: number
  backend_utilization_pct: number; error_rate_pct: number
  upstream_disconnect: boolean; tool_drift: boolean; window_s: number; webhook_url: string
}
export interface AlertItem {
  id: string; key: string; rule: string; status: 'firing' | 'acknowledged' | 'resolved'
  severity: 'warning' | 'critical'; title: string; detail: string
  first_ts: number; last_ts: number; acknowledged_ts?: number | null; resolved_ts?: number | null
  value?: number; threshold?: number
}
export interface SloSummary {
  compliant: boolean; window_s: number; samples: number
  interactive_p95_ms: number; interactive_p99_ms: number; max_queue_wait_ms: number; error_rate_pct: number
  targets: Record<string, number>
}
export interface AlertsSnapshot {
  rules: AlertRule; active: AlertItem[]; history: AlertItem[]
  firing_count: number; acknowledged_count: number; slo: SloSummary | null
}

export interface ObservabilityStatus {
  otel: { enabled: boolean; endpoint: string | null; service_name: string; header_names: string[]; queued: number; exported: number; dropped: number; last_error: string | null }
  history: { enabled: boolean; db_path: string | null; retention_hours: number; stored_calls: number }
}

export interface Diagnostics {
  version: string; started_ts: number; uptime_s: number; python: string; platform: string
  executable_is_venv: boolean; qos_enabled: boolean; trust_enabled: boolean; trust_mode: string
  token_bucket: boolean; tasks_mode: string
  protocol_versions: { modern: string[]; legacy: string[] }
  security: {
    admin_token_set: boolean; admin_loopback_allowed: boolean; stdio_allowlist: string[]
    upstream_private_allowed: boolean; extra_origins: number
    admin_port?: number | null; mcp_token_set?: boolean; agent_auth_enabled?: boolean
    upstream_dns_recheck?: boolean; max_response_bytes?: number
  }
  counts: {
    upstreams: number; sessions: number; calls_recorded: number; window_rows: number
    registered_agents?: number; upstream_policies?: number; tool_overrides?: number
  }
  observability?: ObservabilityStatus
  capabilities_matrix?: Record<string, unknown>
  controller: { config_updates: number; last_update_ts: number | null }
  legacy_target: string | null
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export function isOfflineMessage(msg: string | null | undefined): boolean {
  return !!msg && msg.includes('not reachable')
}

const TOKEN_KEY = 'mcpqos.adminToken'
export const adminToken = {
  get: (): string => { try { return sessionStorage.getItem(TOKEN_KEY) ?? '' } catch { return '' } },
  set: (v: string) => { try { v ? sessionStorage.setItem(TOKEN_KEY, v) : sessionStorage.removeItem(TOKEN_KEY) } catch { /* private mode */ } },
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = adminToken.get()
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch {
    throw new ApiError(0, 'The gateway is not reachable.')
  }
  const text = await res.text()
  let data: unknown = null
  try { data = text ? JSON.parse(text) : null } catch { data = null }
  if (!res.ok && !(res.status === 502 && path === '/control/upstreams')) {
    const msg = (data as { error?: string; detail?: string } | null)?.error
      ?? (data as { detail?: string } | null)?.detail
      ?? (res.status === 401 || res.status === 403
        ? 'The management API refused this request. Open the console on this machine, or set a management token in Settings.'
        : `Request failed (${res.status}).`)
    throw new ApiError(res.status, String(msg))
  }
  return data as T
}

export const api = {
  health: () => request<Health>('GET', '/healthz'),
  state: (windowS = 5) => request<State>('GET', `/control/state?window_s=${windowS}`),
  upstreams: () => request<{ upstreams: Upstream[]; legacy_target: string | null }>('GET', '/control/upstreams'),
  upstream: (id: string) => request<{ upstream: Upstream; scorecard: Scorecard | null }>('GET', `/control/upstreams/${encodeURIComponent(id)}`),
  connect: (b: { name?: string; transport: 'http' | 'stdio'; target: string; auth?: Record<string, unknown> }) =>
    request<{ upstream: Upstream; scorecard: Scorecard | null }>('POST', '/control/upstreams', b),
  configureUpstreamAuth: (id: string, auth: Record<string, unknown>) =>
    request<{ upstream: Upstream; auth: UpstreamAuthSummary }>('POST', `/control/upstreams/${encodeURIComponent(id)}/auth`, auth),
  testUpstream: (id: string) =>
    request<{ ok: boolean; n_tools?: number; latency_ms?: number; auth?: UpstreamAuthSummary; error?: string }>('POST', `/control/upstreams/${encodeURIComponent(id)}/test`),
  startUpstreamOAuth: (id: string, redirectUri?: string) =>
    request<{ authorization_url: string; state: string }>('POST', `/control/upstreams/${encodeURIComponent(id)}/oauth/start`, redirectUri ? { redirect_uri: redirectUri } : {}),
  disconnect: (id: string) => request<unknown>('POST', '/control/upstreams/disconnect', { id }),
  rescan: () => request<{ events: GatewayEvent[] }>('POST', '/control/rescan'),
  sessions: () => request<{ n: number; recent: Session[] }>('GET', '/control/sessions'),
  assignments: () => request<Assignments>('GET', '/control/assignments'),
  setBinding: (agent: string, tool: string, tier: Tier | null) =>
    request<Assignments>('POST', '/control/assignments', { agent, tool, tier }),
  setAssignmentConfig: (b: { enforce?: boolean; agent_defaults?: Record<string, Tier> }) =>
    request<Assignments>('POST', '/control/assignments/config', b),
  policies: () => request<PoliciesSnapshot>('GET', '/control/policies'),
  setUpstreamPolicy: (name: string, policy: PolicyEntry) =>
    request<PoliciesSnapshot>('PUT', `/control/policies/upstream/${encodeURIComponent(name)}`, policy),
  deleteUpstreamPolicy: (name: string) =>
    request<PoliciesSnapshot>('DELETE', `/control/policies/upstream/${encodeURIComponent(name)}`),
  setToolPolicy: (tool: string, policy: PolicyEntry) =>
    request<PoliciesSnapshot>('PUT', `/control/policies/tool/${encodeURIComponent(tool)}`, policy),
  deleteToolPolicy: (tool: string) =>
    request<PoliciesSnapshot>('DELETE', `/control/policies/tool/${encodeURIComponent(tool)}`),
  agents: () => request<AgentsSnapshot>('GET', '/control/agents'),
  upsertAgent: (b: { agent_id: string; description?: string; default_tier?: Tier | null }) =>
    request<AgentsSnapshot>('POST', '/control/agents', b),
  deleteAgent: (agentId: string) =>
    request<AgentsSnapshot>('DELETE', `/control/agents/${encodeURIComponent(agentId)}`),
  setAgentAuthConfig: (b: { require_auth: boolean }) =>
    request<AgentsSnapshot>('POST', '/control/agents/config', b),
  mintAgentToken: (agentId: string, b?: { label?: string; ttl_hours?: number | null }) =>
    request<MintedToken>('POST', `/control/agents/${encodeURIComponent(agentId)}/tokens`, b ?? {}),
  revokeAgentToken: (agentId: string, tokenId: string) =>
    request<AgentsSnapshot>('POST', `/control/agents/${encodeURIComponent(agentId)}/tokens/${encodeURIComponent(tokenId)}/revoke`),
  onboarding: () => request<OnboardingInfo>('GET', '/control/clients/onboarding'),
  toolsCatalog: () => request<{ n: number; tools: CatalogTool[] }>('GET', '/control/tools'),
  testTool: (b: { tool: string; arguments: Record<string, unknown>; tier?: Tier; agent?: string; confirm?: boolean }) =>
    request<{ response: Record<string, unknown>; trace: Call | null }>('POST', '/control/tools/test', b),
  alerts: () => request<AlertsSnapshot>('GET', '/control/alerts'),
  updateAlertRules: (rules: Partial<AlertRule>) =>
    request<AlertsSnapshot>('PUT', '/control/alerts/rules', rules),
  ackAlert: (id: string) =>
    request<AlertsSnapshot>('POST', `/control/alerts/${encodeURIComponent(id)}/ack`),
  observability: () => request<ObservabilityStatus>('GET', '/control/observability'),
  updateObservability: (b: { otel?: Record<string, unknown>; history?: Record<string, unknown> }) =>
    request<ObservabilityStatus>('POST', '/control/observability', b),
  metricsHistory: (sinceHours = 24, bucketS = 60) =>
    request<{ history: ObservabilityStatus['history']; buckets: { ts: number; n: number; rate_rps: number; ok_frac: number; mean_ms: number; max_ms: number; mean_queue_ms: number; mean_exec_ms: number }[] }>('GET', `/control/metrics/history?since_hours=${sinceHours}&bucket_s=${bucketS}`),
  config: (b: { qos_enabled?: boolean; weights?: Record<string, number>; caps?: Record<string, number> }) =>
    request<{ applied: boolean }>('POST', '/control/config', b),
  calls: (limit = 200, since = 0, filters?: { trace_id?: string }) => {
    const q = new URLSearchParams({ limit: String(limit), since: String(since) })
    if (filters?.trace_id) q.set('trace_id', filters.trace_id)
    return request<{ n: number; calls: Call[] }>('GET', `/control/calls?${q.toString()}`)
  },
  events: (limit = 50) => request<{ events: GatewayEvent[] }>('GET', `/control/events?limit=${limit}`),
  trust: (limit = 200) => request<TrustState>('GET', `/trust/state?limit=${limit}`),
  diagnostics: () => request<Diagnostics>('GET', '/control/diagnostics'),
}

export interface Finding { code: string; severity: string; message: string; evidence: string; tool: string }
export interface Scorecard {
  server: string; grade: string; score: number; n_tools: number; transport: string
  findings_by_severity: Record<string, number>; findings: Finding[]; summary: string
}
