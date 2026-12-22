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
export interface Upstream {
  id: string; name: string; transport: 'http' | 'stdio'; target: string; status: string
  n_tools: number; tools: string[]; grade: string | null; score: number | null; n_findings: number
  detail: string | null; added_ts: number; last_scan_ts: number | null; drift: unknown
}
export interface Session {
  client: string; version: string; tier?: string; first_seen?: number; last_seen?: number
  count?: number; [k: string]: unknown
}
export interface Assignments {
  enforce: boolean; bindings: Record<string, Record<string, Tier>>
  agent_defaults: Record<string, Tier>; updated: number | null
  agents: string[]; tools: string[]; servers: { server: string; tools: string[] }[]
}
export interface Call {
  ts: number; agent: string; tool: string; tier: Tier; backend: string; upstream: string | null
  total_ms: number; queue_ms: number; exec_ms: number; ok: boolean; status: number; error: string | null
}
export interface GatewayEvent { ts: number; event: string; [k: string]: unknown }
export interface TrustState {
  trust_enabled: boolean; mode: string; n: number; blocked: number; reviewed: number
  recent: (GatewayEvent & { tool?: string; risk?: string; score?: number; action?: string; signals?: string[] })[]
}
export interface Diagnostics {
  version: string; started_ts: number; uptime_s: number; python: string; platform: string
  executable_is_venv: boolean; qos_enabled: boolean; trust_enabled: boolean; trust_mode: string
  token_bucket: boolean; tasks_mode: string
  protocol_versions: { modern: string[]; legacy: string[] }
  security: { admin_token_set: boolean; admin_loopback_allowed: boolean; stdio_allowlist: string[];
              upstream_private_allowed: boolean; extra_origins: number }
  counts: { upstreams: number; sessions: number; calls_recorded: number; window_rows: number }
  controller: { config_updates: number; last_update_ts: number | null }
  legacy_target: string | null
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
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
  connect: (b: { name?: string; transport: 'http' | 'stdio'; target: string }) =>
    request<{ upstream: Upstream; scorecard: Scorecard | null }>('POST', '/control/upstreams', b),
  disconnect: (id: string) => request<unknown>('POST', '/control/upstreams/disconnect', { id }),
  rescan: () => request<{ events: GatewayEvent[] }>('POST', '/control/rescan'),
  sessions: () => request<{ n: number; recent: Session[] }>('GET', '/control/sessions'),
  assignments: () => request<Assignments>('GET', '/control/assignments'),
  setBinding: (agent: string, tool: string, tier: Tier | null) =>
    request<Assignments>('POST', '/control/assignments', { agent, tool, tier }),
  setAssignmentConfig: (b: { enforce?: boolean; agent_defaults?: Record<string, Tier> }) =>
    request<Assignments>('POST', '/control/assignments/config', b),
  config: (b: { qos_enabled?: boolean; weights?: Record<string, number>; caps?: Record<string, number> }) =>
    request<{ applied: boolean }>('POST', '/control/config', b),
  calls: (limit = 200, since = 0) => request<{ n: number; calls: Call[] }>('GET', `/control/calls?limit=${limit}&since=${since}`),
  events: (limit = 50) => request<{ events: GatewayEvent[] }>('GET', `/control/events?limit=${limit}`),
  trust: (limit = 200) => request<TrustState>('GET', `/trust/state?limit=${limit}`),
  diagnostics: () => request<Diagnostics>('GET', '/control/diagnostics'),
}

export interface Finding { code: string; severity: string; message: string; evidence: string; tool: string }
export interface Scorecard {
  server: string; grade: string; score: number; n_tools: number; transport: string
  findings_by_severity: Record<string, number>; findings: Finding[]; summary: string
}
