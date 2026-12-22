import { useMemo, useState } from 'react'
import { Ban, Eye, RefreshCw, ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { api } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, clock } from '../lib/format'
import { Banner, Card, CopyCommand, Empty, ErrorNote, GradePill, LoadingRows, Pill, Segmented, Stat, StatusPill, toast } from '../components/ui'
import { ServerDrawer } from './ServerDrawer'

const MODES: Record<string, string> = {
  monitor: 'Scores every call and logs it; never blocks.',
  guard: 'Blocks critical-risk calls and flags high-risk ones for review. Quarantines a server whose scan finds a critical issue.',
  strict: 'Blocks high and critical risk, flags medium for review.',
}
const RISK_TONE: Record<string, 'ok' | 'warn' | 'err' | undefined> = { LOW: 'ok', MEDIUM: 'warn', HIGH: 'err', CRITICAL: 'err' }

export function Security() {
  const trust = usePoll(() => api.trust(500), [], { intervalMs: 3000 })
  const ups = usePoll(() => api.upstreams(), [], { intervalMs: 10000 })
  const calls = usePoll(() => api.calls(2000), [], { intervalMs: 5000 })
  const [open, setOpen] = useState<string | null>(null)
  const [filter, setFilter] = useState<'all' | 'flagged'>('all')
  const [busy, setBusy] = useState(false)

  const decisions = useMemo(() => (trust.data?.recent ?? []).filter(e => e.event === 'tools_call').reverse(), [trust.data])
  const shown = filter === 'all' ? decisions : decisions.filter(d => d.action !== 'allow')
  const uninspected = (calls.data?.calls ?? []).length
  const blocks = useMemo(() => (trust.data?.recent ?? []).filter(e => e.event === 'assignment_block').reverse(), [trust.data])
  const list = ups.data?.upstreams ?? []
  const worst = list.reduce<string | null>((w, u) => (u.grade && (!w || u.grade > w) ? u.grade : w), null)

  const rescan = async () => {
    setBusy(true)
    try {
      const r = await api.rescan()
      toast(r.events.length ? `${r.events.length} server(s) changed since the last scan` : 'No tool definitions changed since the last scan')
      ups.refresh(); trust.refresh()
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    setBusy(false)
  }

  return (
    <>
      <div className="page-head">
        <p>Each server's tool definitions are scanned for prompt injection, hidden instructions and risky capabilities when it connects, and re-checked for silent changes (rug pulls). With the trust layer on, each call's arguments are risk-scored too, and the mode decides what happens.</p>
        <button className="btn" onClick={rescan} disabled={busy || list.length === 0}><RefreshCw size={14} />Rescan servers</button>
      </div>

      {trust.error && <ErrorNote error={trust.error} onRetry={trust.refresh} />}
      {trust.data && !trust.data.trust_enabled && (
        <Banner tone="info"><b>Per-call inspection is off.</b> Server scans still run. To score and gate each call, restart the gateway with <code>TRUST_ENABLED=1</code> and a mode (<code>TRUST_MODE=monitor | guard | strict</code>).</Banner>
      )}

      <div className="grid stats">
        <Stat label="Trust mode" icon={<ShieldCheck size={13} />} value={trust.data ? (trust.data.trust_enabled ? trust.data.mode : 'off') : '—'}
              foot={trust.data?.trust_enabled ? MODES[trust.data.mode] : 'server scans only'} />
        <Stat label="Calls inspected" icon={<Eye size={13} />} value={String(decisions.length)} foot="most recent, kept in memory" />
        <Stat label="Flagged for review" icon={<ShieldQuestion size={13} />} value={String(trust.data?.reviewed ?? 0)} tone={trust.data?.reviewed ? 'warn' : undefined} foot="allowed, marked for a person to check" />
        <Stat label="Blocked" icon={<Ban size={13} />} value={String((trust.data?.blocked ?? 0) + blocks.length)} tone={(trust.data?.blocked ?? 0) + blocks.length ? 'err' : undefined}
              foot={`${trust.data?.blocked ?? 0} by risk · ${blocks.length} by assignment`} />
        <Stat label="Lowest server grade" icon={<ShieldAlert size={13} />} value={worst ?? '—'} tone={worst === 'F' ? 'err' : worst && worst > 'B' ? 'warn' : worst ? 'ok' : undefined}
              foot={list.length ? `${list.length} server${list.length === 1 ? '' : 's'} scanned` : 'no servers connected'} />
      </div>

      <Card flush title="Server scorecards" sub="Grade A–F from the tool-definition scan. Click a server for every finding.">
        {ups.error ? <div className="card-body"><ErrorNote error={ups.error} onRetry={ups.refresh} /></div> : !ups.data ? <div className="card-body"><LoadingRows /></div> : list.length === 0 ? (
          <Empty icon={<ShieldCheck size={18} />} title="No servers to score">Connect a server on the Connected Servers page, or score one without connecting it:
            <span style={{ display: 'block' }}><CopyCommand text="mcp-qos scan https://example.com/mcp" /></span></Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Server</th><th>Grade</th><th className="num">Score</th><th className="num">Findings</th><th>Status</th><th>Definitions</th><th>Last scan</th></tr></thead>
              <tbody>{list.map(u => (
                <tr key={u.id} className="clickable" onClick={() => setOpen(u.id)}>
                  <td style={{ fontWeight: 500 }}>{u.name}</td>
                  <td><GradePill grade={u.grade} /></td>
                  <td className="num">{u.score ?? '—'}</td>
                  <td className="num">{u.n_findings}</td>
                  <td><StatusPill status={u.status} /></td>
                  <td>{u.drift ? <Pill tone="warn">changed since connect</Pill> : <span className="muted">unchanged</span>}</td>
                  <td className="dim">{ago(u.last_scan_ts ?? u.added_ts)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>

      <Card flush title="Per-call decisions" sub="Risk score and the action the mode took, newest first"
            actions={<Segmented label="Filter decisions" value={filter} onChange={setFilter} options={[{ value: 'all', label: 'All' }, { value: 'flagged', label: 'Review & block' }]} />}>
        {!trust.data ? <div className="card-body"><LoadingRows /></div> : !trust.data.trust_enabled ? (
          <Empty icon={<Eye size={18} />} title="Per-call inspection is off">{uninspected ? `${uninspected} recent calls passed the gateway without inspection.` : 'Turn on TRUST_ENABLED to see a decision for each call.'}</Empty>
        ) : shown.length === 0 ? (
          <Empty icon={<Eye size={18} />} title={filter === 'all' ? 'No calls inspected yet' : 'Nothing flagged or blocked'} />
        ) : (
          <div className="table-wrap" style={{ maxHeight: 440 }}>
            <table className="table">
              <thead><tr><th style={{ width: 100 }}>Time</th><th>Tool</th><th>Tier</th><th>Risk</th><th className="num">Score</th><th>Action</th><th>Signals</th></tr></thead>
              <tbody>{shown.slice(0, 300).map((d, i) => (
                <tr key={i}>
                  <td className="mono dim">{clock(d.ts * 1000)}</td>
                  <td className="mono">{d.tool}</td>
                  <td><span className={`tier tier-${d.tier}`}>{String(d.tier)}</span></td>
                  <td><Pill tone={RISK_TONE[d.risk ?? '']}>{d.risk}</Pill></td>
                  <td className="num">{d.score}</td>
                  <td><Pill tone={d.action === 'block' ? 'err' : d.action === 'review' ? 'warn' : undefined}>{d.action}</Pill></td>
                  <td className="mono dim truncate" style={{ maxWidth: 360 }}>{(d.signals ?? []).join(', ') || '—'}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>

      {blocks.length > 0 && (
        <Card flush title="Refused by tier assignment" sub="Calls refused because the agent was not bound to the tool while enforcement was on">
          <div className="table-wrap" style={{ maxHeight: 300 }}>
            <table className="table">
              <thead><tr><th style={{ width: 100 }}>Time</th><th>Agent</th><th>Tool</th></tr></thead>
              <tbody>{blocks.slice(0, 200).map((b, i) => <tr key={i}><td className="mono dim">{clock(b.ts * 1000)}</td><td>{String(b.agent)}</td><td className="mono">{String(b.tool)}</td></tr>)}</tbody>
            </table>
          </div>
        </Card>
      )}

      {open && <ServerDrawer id={open} onClose={() => setOpen(null)} />}
    </>
  )
}
