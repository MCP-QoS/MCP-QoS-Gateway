// Time series built in the browser from successive /control/state polls. The gateway keeps only a
// rolling window, so history covers the time this console has been open (stated on every chart).
import { useSyncExternalStore } from 'react'
import { api, State, TIERS, Tier } from './api'

export interface Sample {
  t: number
  tiers: Partial<Record<Tier, { p50: number; p95: number; p99: number; rps: number; queue: number; ok: number; n: number }>>
  backends: Record<string, { rps: number; server: number; queue: number; cap: number; inFlight: number; waiting: number }>
  totalRps: number; waiting: number; inFlight: number
}

let samples: Sample[] = []
let last: State | null = null
let lastError: string | null = null
let lastUpdated: number | null = null
let timer: number | null = null
let maxAgeMs = 30 * 60_000
const listeners = new Set<() => void>()
let snapshot: { samples: Sample[]; last: State | null; lastError: string | null; lastUpdated: number | null } = {
  samples, last, lastError, lastUpdated,
}

function emit() { snapshot = { samples, last, lastError, lastUpdated }; listeners.forEach(l => l()) }

function toSample(s: State): Sample {
  const tiers: Sample['tiers'] = {}
  for (const t of TIERS) {
    const x = s.per_tier[t]
    if (x && x.n > 0) tiers[t] = { p50: x.p50_ms, p95: x.p95_ms, p99: x.p99_ms, rps: x.rate_rps, queue: x.mean_queue_ms, ok: x.ok_frac, n: x.n }
  }
  const backends: Sample['backends'] = {}
  const names = new Set([...Object.keys(s.per_backend), ...Object.keys(s.config.gates)])
  let waiting = 0, inFlight = 0
  for (const b of names) {
    const st = s.per_backend[b]; const g = s.config.gates[b]
    backends[b] = { rps: st?.rate_rps ?? 0, server: st?.mean_server_ms ?? 0, queue: st?.mean_queue_ms ?? 0,
                    cap: g?.capacity ?? 0, inFlight: g?.in_flight ?? 0, waiting: g?.waiting ?? 0 }
    waiting += g?.waiting ?? 0; inFlight += g?.in_flight ?? 0
  }
  const totalRps = Object.values(s.per_tier).reduce((a, x) => a + (x?.rate_rps ?? 0), 0)
  return { t: Date.now(), tiers, backends, totalRps, waiting, inFlight }
}

async function tick() {
  try {
    const s = await api.state(5)
    last = s; lastError = null; lastUpdated = Date.now()
    samples = [...samples, toSample(s)].filter(x => x.t >= Date.now() - maxAgeMs)
  } catch (e) {
    lastError = e instanceof Error ? e.message : String(e)
  }
  emit()
}

export function startHistory(intervalMs: number, live: boolean, historyMin: number) {
  maxAgeMs = historyMin * 60_000
  if (timer !== null) window.clearInterval(timer)
  timer = null
  if (!live) return
  tick()
  timer = window.setInterval(() => { if (document.visibilityState === 'visible') tick() }, intervalMs)
}

export function clearHistory() { samples = []; emit() }

export function refreshHistory(): Promise<void> { return tick() }

export function useHistory() {
  return useSyncExternalStore(cb => { listeners.add(cb); return () => listeners.delete(cb) }, () => snapshot)
}

/** True if any sample in the list saw at least one call. */
export function hasTraffic(xs: Sample[]): boolean {
  return xs.some(s => Object.values(s.tiers).some(t => (t?.n ?? 0) > 0))
}
