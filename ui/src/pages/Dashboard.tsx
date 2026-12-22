import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, AlertTriangle, ArrowRight, CheckCircle2, Clock, Hourglass, Layers, Server, Users } from 'lucide-react'
import { computeSystemHealth, useAlerts } from '../lib/alertsStore'
import { TIERS, api } from '../lib/api'
import { hasTraffic, useHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { ago, ms, num, pct, tierVar } from '../lib/format'
import { LineChart, Sparkline, StackedBarChart } from '../components/Chart'
import { Card, Empty, ErrorNote, Gauge, GradePill, LoadingRows, Pill, Segmented, StalePill, Stat, StatusPill, TierLabel } from '../components/ui'
import { describeEvent, EVENT_LABEL, NoTraffic } from './common'

type Pct = 'p50' | 'p95' | 'p99'

export function Dashboard() {
  const { samples, last, lastError, lastUpdated } = useHistory()
  const ups = usePoll(() => api.upstreams(), [], { intervalMs: 5000 })
  const sessions = usePoll(() => api.sessions(), [], { intervalMs: 5000 })
  const events = usePoll(() => api.events(8), [], { intervalMs: 5000 })
  const alertsSnap = useAlerts()
  const recentCalls = usePoll(() => api.calls(500), [], { intervalMs: 5000 })
  const [latPct, setLatPct] = useState<Pct>('p95')
  const traffic = hasTraffic(samples)
  const recent = samples.slice(-60)
  const sysHealth = computeSystemHealth(alertsSnap.data)

  // Mean wait at the admission gate, weighted by calls per tier, in the gateway's last 5 s window.
  const queueOf = (tiers: typeof samples[number]['tiers']) => {
    let n = 0, sum = 0
    for (const t of TIERS) { const x = tiers[t]; if (x?.n) { n += x.n; sum += x.n * x.queue } }
    return n ? sum / n : null
  }
  const queueNow = samples.length ? queueOf(samples[samples.length - 1].tiers) : null
  const TIER_SHORT: Record<string, string> = { interactive: 'int', batch: 'batch', background: 'bg' }
  const queueFoot = samples.length
    ? TIERS.filter(t => samples[samples.length - 1].tiers[t]?.n).map(t => `${TIER_SHORT[t]} ${ms(samples[samples.length - 1].tiers[t]!.queue).replace(' ms', '')}`).join(' · ')
    : ''

  const callRows = recentCalls.data?.calls ?? []
  const topTools = useMemo(() => {
    const map = new Map<string, { n: number; maxMs: number; sumMs: number }>()
    for (const c of callRows) {
      const e = map.get(c.tool) ?? { n: 0, maxMs: 0, sumMs: 0 }
      e.n++; e.sumMs += c.total_ms; e.maxMs = Math.max(e.maxMs, c.total_ms)
      map.set(c.tool, e)
    }
    return Array.from(map.entries())
      .map(([tool, v]) => ({ tool, n: v.n, meanMs: v.sumMs / v.n, maxMs: v.maxMs }))
      .sort((a, b) => b.meanMs - a.meanMs)
      .slice(0, 5)
  }, [callRows])

  const topAgents = useMemo(() => {
    const map = new Map<string, { n: number; errs: number; verified: boolean }>()
    for (const c of callRows) {
      const e = map.get(c.agent) ?? { n: 0, errs: 0, verified: !!c.identity_verified }
      e.n++; if (!c.ok) e.errs++; e.verified = e.verified || !!c.identity_verified
      map.set(c.agent, e)
    }
    return Array.from(map.entries())
      .map(([agent, v]) => ({ agent, ...v }))
      .sort((a, b) => b.n - a.n)
      .slice(0, 5)
  }, [callRows])

  const recentFailures = useMemo(() => callRows.filter(c => !c.ok).slice(0, 5), [callRows])

  const now = samples[samples.length - 1]
  const rps = now?.totalRps ?? 0
  const tierNow = (t: (typeof TIERS)[number]) => last?.per_tier[t]
  const totals = TIERS.reduce((a, t) => { const x = tierNow(t); return x ? { n: a.n + x.n, ok: a.ok + x.n * x.ok_frac } : a }, { n: 0, ok: 0 })
  const okFrac = totals.n ? totals.ok / totals.n : null
  const upList = ups.data?.upstreams ?? []
  const ready = upList.filter(u => u.status === 'ready').length
  const gates = Object.entries(last?.config.gates ?? {})
  const stale = !!lastError && !!last

  if (lastError && !last) return <ErrorNote error={lastError} />

  const tierTotalRps = TIERS.reduce((sum, t) => sum + (tierNow(t)?.rate_rps ?? 0), 0)

  return (
    <>
      <div className="grid stats">
        <Stat label="Throughput" icon={<Activity size={13} />} value={traffic ? num(rps, 1) : '0'} unit="calls/s"
              foot={stale ? <StalePill updatedMs={lastUpdated} /> : 'last 5 s, all tiers'}
              spark={traffic ? <Sparkline values={recent.map(s => s.totalRps)} /> : null} />
        <Stat label="Interactive p95" icon={<Clock size={13} />} value={tierNow('interactive')?.n ? ms(tierNow('interactive')!.p95_ms).replace(' ms', '') : '—'} unit={tierNow('interactive')?.n ? 'ms' : undefined}
              foot={tierNow('interactive')?.n ? `p50 ${ms(tierNow('interactive')!.p50_ms)}` : 'no interactive calls in the last 5 s'}
              spark={traffic ? <Sparkline color="var(--tier-interactive)" values={recent.map(s => s.tiers.interactive?.p95 ?? null)} /> : null} />
        <Stat label="Success rate" icon={<CheckCircle2 size={13} />} value={okFrac === null ? '—' : pct(okFrac).replace('%', '')} unit={okFrac === null ? undefined : '%'}
              tone={okFrac === null ? undefined : okFrac >= 0.99 ? 'ok' : okFrac >= 0.95 ? 'warn' : 'err'}
              foot={totals.n ? `${num(totals.n, 0)} calls in the last 5 s` : 'no calls in the last 5 s'} />
        <Stat label="Queued now" icon={<Layers size={13} />} value={num(now?.waiting ?? 0, 0)} unit="waiting"
              tone={(now?.waiting ?? 0) > 0 ? 'warn' : undefined}
              foot={`${num(now?.inFlight ?? 0, 0)} running across ${gates.length} gate${gates.length === 1 ? '' : 's'}`}
              spark={traffic ? <Sparkline color="var(--warn)" values={recent.map(s => s.waiting)} /> : null} />
        <Stat label="Queue wait" icon={<Hourglass size={13} />}
              value={queueNow === null ? '—' : ms(queueNow).replace(' ms', '')} unit={queueNow === null ? undefined : 'ms'}
              foot={queueNow === null ? 'no calls in the last 5 s' : `${queueFoot} ms`}
              spark={traffic ? <Sparkline color="var(--tier-background)" values={recent.map(s => queueOf(s.tiers))} /> : null} />
        <Stat label="Servers" icon={<Server size={13} />}
              value={ups.data ? (upList.length ? `${ready}` : ups.data.legacy_target ? 'Built-in' : '0') : '—'}
              unit={ups.data && upList.length ? `of ${upList.length} ready` : undefined}
              foot={ups.data?.legacy_target && upList.length === 0 ? `target ${ups.data.legacy_target}` : `${upList.reduce((a, u) => a + u.n_tools, 0)} registered tools`} />
        <Stat label="Agents observed" icon={<Users size={13} />} value={sessions.data ? num(sessions.data.n, 0) : '—'}
              foot={sessions.data?.recent[0] ? `latest ${sessions.data.recent[0].client} · ${ago(sessions.data.recent[0].last_seen)}` : 'no MCP handshakes yet'} />
        <Stat label="System & SLO" icon={<AlertTriangle size={13} />}
              value={sysHealth.label}
              tone={sysHealth.tone}
              foot={<Link to="/alerts" className="dim">{sysHealth.detail}</Link>} />
      </div>

      <div className="grid two-wide">
        <Card title="Latency by tier" sub="End-to-end at the gateway, sampled since this page opened"
              actions={<Segmented label="Latency percentile" value={latPct} onChange={setLatPct} options={[{ value: 'p50', label: 'p50' }, { value: 'p95', label: 'p95' }, { value: 'p99', label: 'p99' }]} />}>
          {traffic ? (
            <LineChart ariaLabel={`${latPct} latency by tier`} unit="ms" height={224}
                       series={TIERS.map(t => ({ key: t, label: t, color: tierVar(t), points: samples.map(s => [s.t, s.tiers[t]?.[latPct] ?? null] as [number, number | null]) }))} />
          ) : <NoTraffic />}
        </Card>
        <Card title="Traffic by tier" sub="Stacked throughput share over recent samples"
              actions={tierTotalRps > 0 ? <span className="num muted" style={{ fontSize: 12 }}>{num(tierTotalRps, 1)} calls/s</span> : undefined}>
          {traffic ? (
            <div className="stack" style={{ gap: 14 }}>
              <StackedBarChart ariaLabel="Traffic by tier over time" unit="/s" height={192}
                               series={TIERS.map(t => ({ key: t, label: t, color: tierVar(t), points: samples.map(s => [s.t, s.tiers[t]?.rps ?? 0] as [number, number | null]) }))} />
              {tierTotalRps > 0 && (
                <div className="stack" style={{ gap: 6 }}>
                  <div className="sharebar" aria-label="Current tier share">
                    {TIERS.map(t => {
                      const share = ((tierNow(t)?.rate_rps ?? 0) / tierTotalRps) * 100
                      return share > 0 ? <span key={t} style={{ width: `${share}%`, background: tierVar(t) }} title={`${t}: ${share.toFixed(0)}%`} /> : null
                    })}
                  </div>
                  <div className="row between" style={{ fontSize: 11 }}>
                    {TIERS.map(t => {
                      const share = tierTotalRps ? ((tierNow(t)?.rate_rps ?? 0) / tierTotalRps) * 100 : 0
                      return <span key={t} className="muted num"><TierLabel tier={t} /> {share.toFixed(0)}%</span>
                    })}
                  </div>
                </div>
              )}
            </div>
          ) : <NoTraffic compact />}
        </Card>
      </div>

      <div className="grid two">
        <Card title="Admission gates" sub="Concurrency per backend: running vs. cap, server time and queue wait"
              actions={<Link className="btn sm ghost" to="/admission">Manage <ArrowRight size={13} /></Link>}>
          {!last ? <LoadingRows /> : gates.length === 0 ? (
            <Empty icon={<Layers size={18} />} title="No gates yet">A gate appears for each backend the first time a call reaches it.</Empty>
          ) : (
            <div className="stack" style={{ gap: 14 }}>
              {gates.map(([b, g]) => {
                const st = last.per_backend[b]
                return (
                  <div key={b} className="stack" style={{ gap: 5 }}>
                    <div className="row between">
                      <span className="mono" style={{ fontWeight: 500 }}>{b}</span>
                      <span className="num muted" style={{ fontSize: 12 }}>
                        {g.in_flight}/{g.capacity} running
                        {g.waiting ? <> · <span style={{ color: 'var(--warn)' }}>{g.waiting} waiting</span></> : null}
                        {st ? <> · srv {ms(st.mean_server_ms)} · q {ms(st.mean_queue_ms)}</> : null}
                      </span>
                    </div>
                    <Gauge value={g.in_flight} max={g.capacity} />
                  </div>
                )
              })}
            </div>
          )}
        </Card>

        <Card title="Tiers right now" sub="Last 5 s" flush>
          {!last ? <div className="card-body"><LoadingRows /></div> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Tier</th><th className="num">Weight</th><th className="num">Calls/s</th><th className="num">p50</th><th className="num">p95</th><th className="num">Queue</th><th className="num">OK</th></tr></thead>
                <tbody>
                  {TIERS.map(t => { const x = last.per_tier[t]; return (
                    <tr key={t}>
                      <td><TierLabel tier={t} /></td>
                      <td className="num">{num(last.config.weights[t], 2)}</td>
                      <td className="num">{x?.n ? num(x.rate_rps, 1) : '—'}</td>
                      <td className="num">{x?.n ? ms(x.p50_ms) : '—'}</td>
                      <td className="num">{x?.n ? ms(x.p95_ms) : '—'}</td>
                      <td className="num">{x?.n ? ms(x.mean_queue_ms) : '—'}</td>
                      <td className="num">{x?.n ? pct(x.ok_frac) : '—'}</td>
                    </tr>
                  ) })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <div className="grid two">
        <Card title="Connected servers" flush actions={<Link className="btn sm ghost" to="/servers">All servers <ArrowRight size={13} /></Link>}>
          {ups.error ? <div className="card-body"><ErrorNote error={ups.error} onRetry={ups.refresh} /></div> : !ups.data ? <div className="card-body"><LoadingRows /></div> : upList.length === 0 ? (
            <Empty icon={<Server size={18} />} title="No MCP servers connected"
                   action={<Link className="btn primary sm" to="/servers">Connect a server</Link>}>
              {ups.data.legacy_target ? <>Calls go to the built-in target <code>{ups.data.legacy_target}</code>.</> : 'Connect an HTTP or stdio server to expose its tools.'}
            </Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Server</th><th>Status</th><th className="num">Tools</th><th>Trust</th></tr></thead>
                <tbody>{upList.slice(0, 6).map(u => (
                  <tr key={u.id}><td><div style={{ fontWeight: 500 }}>{u.name}</div><div className="dim mono truncate">{u.transport} · {u.target}</div></td>
                    <td><StatusPill status={u.status} /></td><td className="num">{u.n_tools}</td><td><GradePill grade={u.grade} /></td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="Recent gateway events" flush actions={<Link className="btn sm ghost" to="/security">Security & Trust <ArrowRight size={13} /></Link>}>
          {events.error ? <div className="card-body"><ErrorNote error={events.error} onRetry={events.refresh} /></div> : !events.data ? <div className="card-body"><LoadingRows rows={3} /></div> : events.data.events.length === 0 ? (
            <Empty icon={<Activity size={18} />} title="No events yet">Connecting servers, changing caps or tier assignments, and tool-list scans show up here.</Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th style={{ width: 100 }}>When</th><th style={{ width: 185 }}>Event</th><th>Detail</th></tr></thead>
                <tbody>{events.data.events.map((e, i) => (
                  <tr key={i}><td className="dim">{ago(e.ts)}</td><td>{EVENT_LABEL[e.event] ?? e.event}</td><td className="mono truncate" style={{ maxWidth: 420 }}>{describeEvent(e)}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <div className="grid three">
        <Card title="Slowest tools" sub="Mean total latency in recent calls" flush actions={<Link className="btn sm ghost" to="/tools">Explorer <ArrowRight size={13} /></Link>}>
          {topTools.length === 0 ? <div className="card-body"><p className="muted" style={{ margin: 0 }}>No calls recorded yet.</p></div> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>Tool</th><th className="num">Calls</th><th className="num">Mean</th><th className="num">Peak</th></tr></thead>
              <tbody>{topTools.map(t => (
                <tr key={t.tool}><td className="mono truncate" style={{ maxWidth: 160 }}>{t.tool}</td><td className="num">{t.n}</td><td className="num">{ms(t.meanMs)}</td><td className="num dim">{ms(t.maxMs)}</td></tr>
              ))}</tbody>
            </table></div>
          )}
        </Card>

        <Card title="Busiest agents" sub="Recent call volume & errors" flush actions={<Link className="btn sm ghost" to="/agents">Manage <ArrowRight size={13} /></Link>}>
          {topAgents.length === 0 ? <div className="card-body"><p className="muted" style={{ margin: 0 }}>No agent traffic yet.</p></div> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>Agent</th><th>Trust</th><th className="num">Calls</th><th className="num">Errors</th></tr></thead>
              <tbody>{topAgents.map(a => (
                <tr key={a.agent}><td className="truncate" style={{ maxWidth: 140 }}>{a.agent}</td>
                  <td>{a.verified ? <Pill tone="ok">Verified</Pill> : <Pill tone="outline">Self</Pill>}</td>
                  <td className="num">{a.n}</td><td className="num" style={{ color: a.errs ? 'var(--err)' : undefined }}>{a.errs}</td></tr>
              ))}</tbody>
            </table></div>
          )}
        </Card>

        <Card title="Recent failures" sub="Latest non-OK tool executions" flush actions={<Link className="btn sm ghost" to="/traces">Traces <ArrowRight size={13} /></Link>}>
          {recentFailures.length === 0 ? <div className="card-body"><p className="muted" style={{ margin: 0 }}>Zero recent failures.</p></div> : (
            <div className="table-wrap"><table className="table">
              <thead><tr><th>Tool</th><th>Agent</th><th>Error</th></tr></thead>
              <tbody>{recentFailures.map((c, i) => (
                <tr key={i}><td className="mono truncate" style={{ maxWidth: 120 }}>{c.tool}</td><td className="dim">{c.agent}</td>
                  <td className="truncate" style={{ maxWidth: 180, color: 'var(--err)' }}>{c.error ?? `HTTP ${c.status}`}</td></tr>
              ))}</tbody>
            </table></div>
          )}
        </Card>
      </div>
    </>
  )
}
