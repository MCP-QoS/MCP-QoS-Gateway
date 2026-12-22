import { useMemo, useState } from 'react'
import { Ban, Eye, RefreshCw, ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import { api } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, clock } from '../lib/format'
import { Banner, Card, CopyCommand, Empty, ErrorNote, GradePill, LoadingRows, Pill, Segmented, Stat, StatusPill, toast } from '../components/ui'
import { ServerDrawer } from './ServerDrawer'
import { describeEvent, EVENT_LABEL } from './common'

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
  const events = usePoll(() => api.events(50), [], { intervalMs: 10000 })
  const [open, setOpen] = useState<string | null>(null)
  const [filter, setFilter] = useState<'all' | 'flagged'>('all')
  const [busy, setBusy] = useState(false)

  const decisions = useMemo(() => (trust.data?.recent ?? []).filter(e => e.event === 'tools_call').reverse(), [trust.data])
  const shown = filter === 'all' ? decisions : decisions.filter(d => d.action !== 'allow')
  const uninspected = (calls.data?.calls ?? []).length
  const blocks = useMemo(() => (trust.data?.recent ?? []).filter(e => e.event === 'assignment_block').reverse(), [trust.data])
  const scanEvents = useMemo(() => (events.data?.events ?? []).filter(e => ['upstream_connect', 'rescan', 'tools_list'].includes(e.event)), [events.data])
  const list = ups.data?.upstreams ?? []
  const worst = list.reduce<string | null>((w, u) => (u.grade && (!w || u.grade > w) ? u.grade : w), null)

  const rescan = async () => {
    setBusy(true)
    try {
      const r = await api.rescan()
      toast(r.events.length ? `${r.events.length} server(s) changed since the last scan` : 'No tool definitions changed since the last scan')
      ups.refresh(); trust.refresh(); events.refresh()
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    setBusy(false)
  }

  const modeLabel = trust.data ? (trust.data.trust_enabled ? trust.data.mode.toUpperCase() : 'OFF') : '—'
  const modeTone: 'ok' | 'warn' | 'err' | undefined = !trust.data ? undefined
    : !trust.data.trust_enabled ? 'warn'
    : trust.data.mode === 'strict' ? 'err'
    : trust.data.mode === 'guard' ? 'ok'
    : undefined

  return (
    <>
      <div className="page-head">
        <p>Tool definitions are scanned for prompt injection, hidden instructions and risky capabilities at connect time, and re-checked for silent drift (rug pulls). With per-call inspection on, call arguments are risk-scored too.</p>
        <div className="row">
          {trust.data && <Pill tone={modeTone}>Mode: {modeLabel}</Pill>}
          <button type="button" className="btn" onClick={rescan} disabled={busy || list.length === 0}><RefreshCw size={14} />Rescan servers</button>
        </div>
      </div>

      {trust.error && <ErrorNote error={trust.error} onRetry={trust.refresh} />}
      {trust.data && !trust.data.trust_enabled && (
        <Banner tone="info"><span><b>Per-call inspection is OFF.</b> Connect-time server scans still run when you register upstreams, while the built-in target and individual call payloads are not risk-scored. Start with <code>TRUST_ENABLED=1</code> and <code>TRUST_MODE=monitor|guard|strict</code> to score calls.</span></Banner>
      )}

      <div className="grid stats">
        <Stat label="Trust mode" icon={<ShieldCheck size={13} />} value={modeLabel}
              tone={modeTone}
              foot={trust.data?.trust_enabled ? MODES[trust.data.mode] : 'server scans only (built-in tools unscanned)'} />
        <Stat label="Servers inspected" value={ups.data ? String(list.length) : '—'}
              foot={ups.data && list.length === 0 ? 'no connected servers scanned yet' : 'with A–F scorecards'} />
        <Stat label="Calls inspected" icon={<Eye size={13} />} value={trust.data ? (trust.data.trust_enabled ? String(decisions.length) : 'Off') : '—'}
              foot={trust.data && !trust.data.trust_enabled && uninspected ? `${uninspected} recent calls uninspected` : 'kept in memory'} />
        <Stat label="Flagged for review" icon={<ShieldQuestion size={13} />} value={trust.data ? String(trust.data.reviewed ?? 0) : '—'} tone={trust.data?.reviewed ? 'warn' : undefined} foot="allowed, marked to review" />
        <Stat label="Blocked" icon={<Ban size={13} />} value={trust.data ? String((trust.data.blocked ?? 0) + blocks.length) : '—'} tone={(trust.data?.blocked ?? 0) + blocks.length ? 'err' : undefined}
              foot={trust.data ? `${trust.data.blocked ?? 0} by risk · ${blocks.length} by assignment` : 'risk + assignment'} />
        <Stat label="Lowest grade" icon={<ShieldAlert size={13} />} value={worst ?? (list.length === 0 ? 'Not scanned' : '—')} tone={worst === 'F' ? 'err' : worst && worst > 'B' ? 'warn' : worst ? 'ok' : undefined}
              foot={list.length ? `${list.length} server${list.length === 1 ? '' : 's'} scanned` : 'connect a server to grade'} />
      </div>

      <Card flush title="Server scorecards" sub="Grade A–F from the tool-definition scan. Click any row for every finding and tool.">
        {ups.error ? <div className="card-body"><ErrorNote error={ups.error} onRetry={ups.refresh} /></div> : !ups.data ? <div className="card-body"><LoadingRows /></div> : list.length === 0 ? (
          <Empty icon={<ShieldCheck size={18} />} title="No servers to score">Connect a server on Connected Servers, or score one without connecting it:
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
          <Empty icon={<Eye size={18} />} title="Per-call inspection is off">{uninspected ? `${uninspected} recent calls passed the gateway without inspection.` : 'Turn on TRUST_ENABLED=1 to see a decision for each call.'}</Empty>
        ) : shown.length === 0 ? (
          <Empty icon={<Eye size={18} />} title={filter === 'all' ? 'No calls inspected yet' : 'Nothing flagged or blocked'} />
        ) : (
          <div className="table-wrap" style={{ maxHeight: 420 }}>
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

      {scanEvents.length > 0 && (
        <Card flush title="Scan & drift history" sub="Connect-time scans, tool-list checks and rug-pull rescans">
          <div className="table-wrap" style={{ maxHeight: 260 }}>
            <table className="table">
              <thead><tr><th style={{ width: 110 }}>Time</th><th style={{ width: 190 }}>Event</th><th>Detail</th></tr></thead>
              <tbody>{scanEvents.slice(0, 50).map((e, i) => (
                <tr key={i}><td className="mono dim">{clock(e.ts * 1000)}</td><td>{EVENT_LABEL[e.event] ?? e.event}</td><td className="mono truncate">{describeEvent(e)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </Card>
      )}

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
