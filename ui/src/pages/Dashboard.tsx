import { Link } from 'react-router-dom'
import { Activity, ArrowRight, CheckCircle2, Clock, Layers, Server, Users } from 'lucide-react'
import { api, TIERS } from '../lib/api'
import { hasTraffic, useHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { ago, ms, num, pct, tierVar } from '../lib/format'
import { LineChart, Sparkline } from '../components/Chart'
import { Card, Empty, ErrorNote, Gauge, GradePill, LoadingRows, Stat, StatusPill, TierLabel } from '../components/ui'
import { describeEvent, EVENT_LABEL, NoTraffic } from './common'

export function Dashboard() {
  const { samples, last, lastError } = useHistory()
  const ups = usePoll(() => api.upstreams(), [], { intervalMs: 5000 })
  const sessions = usePoll(() => api.sessions(), [], { intervalMs: 5000 })
  const events = usePoll(() => api.events(8), [], { intervalMs: 5000 })
  const traffic = hasTraffic(samples)
  const recent = samples.slice(-60)

  const now = samples[samples.length - 1]
  const rps = now?.totalRps ?? 0
  const tierNow = (t: (typeof TIERS)[number]) => last?.per_tier[t]
  const totals = TIERS.reduce((a, t) => { const x = tierNow(t); return x ? { n: a.n + x.n, ok: a.ok + x.n * x.ok_frac } : a }, { n: 0, ok: 0 })
  const okFrac = totals.n ? totals.ok / totals.n : null
  const upList = ups.data?.upstreams ?? []
  const ready = upList.filter(u => u.status === 'ready').length
  const gates = Object.entries(last?.config.gates ?? {})

  if (lastError && !last) return <ErrorNote error={lastError} />

  return (
    <>
      <div className="grid stats">
        <Stat label="Throughput" icon={<Activity size={13} />} value={traffic ? num(rps, 1) : '0'} unit="calls/s"
              foot="last 5 s, all tiers" spark={traffic ? <Sparkline values={recent.map(s => s.totalRps)} /> : null} />
        <Stat label="Interactive p95" icon={<Clock size={13} />} value={tierNow('interactive')?.n ? ms(tierNow('interactive')!.p95_ms).replace(' ms', '') : '—'} unit={tierNow('interactive')?.n ? 'ms' : undefined}
              foot={tierNow('interactive')?.n ? `p50 ${ms(tierNow('interactive')!.p50_ms)}` : 'no interactive calls in the last 5 s'}
              spark={traffic ? <Sparkline color="var(--tier-interactive)" values={recent.map(s => s.tiers.interactive?.p95 ?? null)} /> : null} />
        <Stat label="Success" icon={<CheckCircle2 size={13} />} value={okFrac === null ? '—' : pct(okFrac).replace('%', '')} unit={okFrac === null ? undefined : '%'}
              tone={okFrac === null ? undefined : okFrac >= 0.99 ? 'ok' : okFrac >= 0.95 ? 'warn' : 'err'} foot={totals.n ? `${num(totals.n, 0)} calls in the last 5 s` : 'no calls in the last 5 s'} />
        <Stat label="Queued now" icon={<Layers size={13} />} value={num(now?.waiting ?? 0, 0)} unit="waiting"
              foot={`${num(now?.inFlight ?? 0, 0)} running across ${gates.length} gate${gates.length === 1 ? '' : 's'}`}
              spark={traffic ? <Sparkline color="var(--warn)" values={recent.map(s => s.waiting)} /> : null} />
        <Stat label="Servers" icon={<Server size={13} />} value={ups.data ? `${ready}` : '—'} unit={ups.data ? `of ${upList.length} ready` : undefined}
              foot={ups.data?.legacy_target ? 'no servers registered; forwarding to the built-in target' : `${upList.reduce((a, u) => a + u.n_tools, 0)} tools exposed`} />
        <Stat label="Agents seen" icon={<Users size={13} />} value={sessions.data ? num(sessions.data.n, 0) : '—'}
              foot={sessions.data?.recent[0] ? `latest ${sessions.data.recent[0].client} · ${ago(sessions.data.recent[0].last_seen)}` : 'no MCP handshakes yet'} />
      </div>

      <div className="grid two">
        <Card title="p95 latency by tier" sub="End-to-end at the gateway, sampled every refresh since this page opened">
          {traffic ? (
            <LineChart ariaLabel="p95 latency by tier" unit="ms" height={220}
                       series={TIERS.map(t => ({ key: t, label: t, color: tierVar(t), points: samples.map(s => [s.t, s.tiers[t]?.p95 ?? null] as [number, number | null]) }))} />
          ) : <NoTraffic />}
        </Card>
        <Card title="Admission gates" sub="Concurrency per backend: running vs. cap, and calls waiting"
              actions={<Link className="btn sm ghost" to="/admission">Manage <ArrowRight size={13} /></Link>}>
          {!last ? <LoadingRows /> : gates.length === 0 ? (
            <Empty icon={<Layers size={18} />} title="No gates yet">A gate appears for each backend the first time a call reaches it.</Empty>
          ) : (
            <div className="stack" style={{ gap: 14 }}>
              {gates.map(([b, g]) => (
                <div key={b} className="stack" style={{ gap: 6 }}>
                  <div className="row between"><span className="mono">{b}</span>
                    <span className="num muted">{g.in_flight}/{g.capacity} running{g.waiting ? <> · <span style={{ color: 'var(--warn)' }}>{g.waiting} waiting</span></> : null}</span></div>
                  <Gauge value={g.in_flight} max={g.capacity} />
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <div className="grid two">
        <Card title="Tiers right now" sub="Last 5 s" flush>
          {!last ? <div className="card-body"><LoadingRows /></div> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Tier</th><th className="num">Weight</th><th className="num">Calls/s</th><th className="num">p50</th><th className="num">p95</th><th className="num">Queue</th></tr></thead>
                <tbody>
                  {TIERS.map(t => { const x = last.per_tier[t]; return (
                    <tr key={t}>
                      <td><TierLabel tier={t} /></td>
                      <td className="num">{num(last.config.weights[t], 2)}</td>
                      <td className="num">{x?.n ? num(x.rate_rps, 1) : '—'}</td>
                      <td className="num">{x?.n ? ms(x.p50_ms) : '—'}</td>
                      <td className="num">{x?.n ? ms(x.p95_ms) : '—'}</td>
                      <td className="num">{x?.n ? ms(x.mean_queue_ms) : '—'}</td>
                    </tr>
                  ) })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="Connected servers" flush actions={<Link className="btn sm ghost" to="/servers">All servers <ArrowRight size={13} /></Link>}>
          {ups.error ? <div className="card-body"><ErrorNote error={ups.error} onRetry={ups.refresh} /></div> : !ups.data ? <div className="card-body"><LoadingRows /></div> : upList.length === 0 ? (
            <Empty icon={<Server size={18} />} title="No MCP servers connected"
                   action={<Link className="btn primary sm" to="/servers">Connect a server</Link>}>
              {ups.data.legacy_target ? <>Calls go to the built-in target <code>{ups.data.legacy_target}</code>.</> : null}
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
      </div>

      <Card title="Recent gateway events" flush actions={<Link className="btn sm ghost" to="/security">Security & Trust <ArrowRight size={13} /></Link>}>
        {!events.data ? <div className="card-body"><LoadingRows rows={3} /></div> : events.data.events.length === 0 ? (
          <Empty icon={<Activity size={18} />} title="No events yet">Connecting servers, changing caps or tier assignments, and tool-list scans show up here.</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th style={{ width: 120 }}>When</th><th style={{ width: 220 }}>Event</th><th>Detail</th></tr></thead>
              <tbody>{events.data.events.map((e, i) => (
                <tr key={i}><td className="dim">{ago(e.ts)}</td><td>{EVENT_LABEL[e.event] ?? e.event}</td><td className="mono truncate" style={{ maxWidth: 560 }}>{describeEvent(e)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
