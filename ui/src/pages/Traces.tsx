import { useEffect, useMemo, useRef, useState } from 'react'
import { Activity, Download, Search, Trash2, X } from 'lucide-react'
import { api, Call, TIERS } from '../lib/api'
import { usePrefs } from '../lib/settings'
import { clock, ms } from '../lib/format'
import { Card, Empty, ErrorNote, LoadingRows, Pill, Segmented, Tip } from '../components/ui'
import { NoTraffic } from './common'

const KEEP = 2000

export function Traces() {
  const prefs = usePrefs()
  const [rows, setRows] = useState<Call[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [tier, setTier] = useState<'all' | (typeof TIERS)[number]>('all')
  const [status, setStatus] = useState<'all' | 'errors'>('all')
  const [backend, setBackend] = useState<string>('all')
  const [agent, setAgent] = useState<string>('all')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState<Call | null>(null)
  const since = useRef(0)

  useEffect(() => {
    let stop = false
    const pull = async () => {
      try {
        const r = await api.calls(500, since.current)
        if (stop) return
        if (r.calls.length) {
          since.current = r.calls[0].ts
          setRows(prev => [...r.calls, ...prev].slice(0, KEEP))
        }
        setError(null)
      } catch (e) { if (!stop) setError(e instanceof Error ? e.message : String(e)) }
      if (!stop) setLoaded(true)
    }
    pull()
    if (!prefs.live) return () => { stop = true }
    const id = window.setInterval(() => { if (document.visibilityState === 'visible') pull() }, Math.min(prefs.intervalMs, 2000))
    return () => { stop = true; window.clearInterval(id) }
  }, [prefs.live, prefs.intervalMs])

  const backends = useMemo(() => Array.from(new Set(rows.map(c => c.backend))).sort(), [rows])
  const agents = useMemo(() => Array.from(new Set(rows.map(c => c.agent))).sort(), [rows])

  const shown = useMemo(() => rows.filter(c =>
    (tier === 'all' || c.tier === tier) &&
    (status === 'all' || !c.ok) &&
    (backend === 'all' || c.backend === backend) &&
    (agent === 'all' || c.agent === agent) &&
    (!q || `${c.tool} ${c.agent} ${c.backend} ${c.upstream ?? ''} ${c.trace_id ?? ''} ${c.session_id ?? ''}`.toLowerCase().includes(q.toLowerCase()))), [rows, tier, status, backend, agent, q])
  const maxMs = Math.max(1, ...shown.slice(0, 200).map(c => c.total_ms))

  const exportJson = () => {
    const blob = new Blob([shown.map(c => JSON.stringify(c)).join('\n') + '\n'], { type: 'application/x-ndjson' })
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
    a.download = `mcpqos-calls-${new Date().toISOString().replace(/[:.]/g, '-')}.jsonl`; a.click()
    URL.revokeObjectURL(a.href)
  }

  return (
    <>
      <div className="page-head">
        <p>Live call stream from the gateway (newest first): caller, priority tier, backend, queue wait at the gate, and server execution time. Keeps up to {KEEP.toLocaleString()} calls in memory.</p>
        <div className="row">
          <button type="button" className="btn" onClick={exportJson} disabled={!shown.length}><Download size={14} />Export JSONL</button>
          <button type="button" className="btn ghost" onClick={() => { setRows([]); setSel(null) }} disabled={!rows.length} title="Clear this view (the gateway keeps its copy)"><Trash2 size={14} />Clear view</button>
        </div>
      </div>

      {error && <ErrorNote error={error} />}

      <Card flush title={<span className="row" style={{ gap: 8 }}>Calls {prefs.live ? <Pill tone="ok" dot pulse>live</Pill> : <Pill>paused</Pill>}<span className="dim num" style={{ fontWeight: 400 }}>{shown.length.toLocaleString()} shown</span></span>}
            actions={<>
              <Segmented label="Tier" value={tier} onChange={setTier} options={[{ value: 'all', label: 'All tiers' }, ...TIERS.map(t => ({ value: t, label: t }))]} />
              <Segmented label="Status" value={status} onChange={setStatus} options={[{ value: 'all', label: 'All' }, { value: 'errors', label: 'Errors' }]} />
              <select id="traces-backend" name="backend" className="select sm" aria-label="Filter by backend" value={backend} onChange={e => setBackend(e.target.value)}>
                <option value="all">All backends</option>
                {backends.map(b => <option key={b} value={b}>{b}</option>)}
              </select>
              <select id="traces-agent" name="agent" className="select sm" aria-label="Filter by agent" value={agent} onChange={e => setAgent(e.target.value)}>
                <option value="all">All agents</option>
                {agents.map(a => <option key={a} value={a}>{a}</option>)}
              </select>
              <div className="row" style={{ position: 'relative' }}><Search size={14} className="dim" style={{ position: 'absolute', left: 9 }} />
                <input id="traces-search" name="search" className="input sm" style={{ paddingLeft: 28, width: 205 }} placeholder="Search tool, agent, trace ID…" value={q} onChange={e => setQ(e.target.value)} aria-label="Search calls" /></div>
            </>}>
        {!loaded ? <div className="card-body"><LoadingRows rows={6} /></div> : rows.length === 0 ? <NoTraffic /> : shown.length === 0 ? (
          <Empty icon={<Search size={18} />} title="No call matches these filters" />
        ) : (
          <div className="table-wrap" style={{ maxHeight: 'calc(100vh - 260px)', minHeight: 300 }}>
            <table className="table">
              <thead><tr><th style={{ width: 92 }}>Time</th><th>Agent</th><th>Tool</th><th>Tier</th><th>Backend</th><th>Trace ID</th><th className="num">Queue</th><th className="num">Exec</th><th className="num">Total</th>
                <th style={{ minWidth: 130 }}><Tip text="Amber: waiting at the gate. Teal: inside the server. Width is relative to the slowest call shown.">Split</Tip></th><th>Status</th></tr></thead>
              <tbody>{shown.slice(0, 500).map((c, i) => (
                <tr key={`${c.ts}-${i}`} className="clickable" onClick={() => setSel(c)} aria-selected={sel === c}>
                  <td className="mono dim">{clock(c.ts * 1000)}</td>
                  <td style={{ maxWidth: 190 }}><div className="row" style={{ gap: 6, flexWrap: 'nowrap' }}><span className="truncate">{c.agent}</span>{c.identity_verified ? <Pill tone="ok">verified</Pill> : null}</div></td>
                  <td className="mono truncate" style={{ maxWidth: 200 }}>{c.tool}</td>
                  <td><span className={`tier tier-${c.tier}`}>{c.tier}</span></td>
                  <td className="mono dim">{c.backend}</td>
                  <td className="mono dim">{c.trace_id ? `${c.trace_id.slice(0, 10)}…` : '—'}</td>
                  <td className="num dim">{ms(c.queue_ms)}</td>
                  <td className="num dim">{ms(c.exec_ms)}</td>
                  <td className="num" style={{ fontWeight: 500 }}>{ms(c.total_ms)}</td>
                  <td><div className="splitbar" style={{ width: `${Math.max(6, (c.total_ms / maxMs) * 100)}%` }}>
                    <span style={{ width: `${(c.queue_ms / Math.max(c.total_ms, 0.001)) * 100}%` }} /><span style={{ flex: 1 }} /></div></td>
                  <td>{c.ok ? <Pill tone="ok">ok</Pill> : <Pill tone="err">{c.status >= 400 ? c.status : 'error'}</Pill>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>

      {sel && (
        <>
          <div className="scrim" style={{ background: 'transparent' }} onClick={() => setSel(null)} />
          <aside className="drawer" role="dialog" aria-label="Call details">
            <div className="modal-head"><h2 className="mono">{sel.tool}</h2><button type="button" className="btn ghost icon sm" aria-label="Close" onClick={() => setSel(null)}><X size={16} /></button></div>
            <div className="modal-body">
              <dl className="kv">
                <dt>Time</dt><dd className="mono">{new Date(sel.ts * 1000).toISOString()}</dd>
                <dt>Agent</dt><dd>{sel.agent} {sel.identity_verified ? <Pill tone="ok">Verified</Pill> : <Pill tone="outline">Self-reported</Pill>}</dd>
                <dt>Tier</dt><dd><span className={`tier tier-${sel.tier}`}>{sel.tier}</span></dd>
                <dt>Server</dt><dd>{sel.upstream ?? <span className="dim">built-in target</span>}</dd>
                <dt>Backend gate</dt><dd className="mono">{sel.backend}{sel.policy_source && <span className="dim"> ({sel.policy_source})</span>}</dd>
                <dt>Classification</dt><dd className="mono">{sel.effect_class ?? '—'} · cost {sel.cost_class ?? '—'}</dd>
                <dt>Protocol</dt><dd className="mono">{sel.protocol_era ?? 'legacy'}{sel.session_id ? ` · session ${sel.session_id.slice(0, 10)}…` : ''}</dd>
                <dt>Trace ID</dt><dd className="mono" style={{ overflowWrap: 'anywhere' }}>{sel.trace_id ?? '—'}</dd>
                {sel.span_id && <><dt>Span / Parent</dt><dd className="mono">{sel.span_id}{sel.parent_span_id ? ` ← ${sel.parent_span_id}` : ''}</dd></>}
                <dt>Total</dt><dd className="num">{ms(sel.total_ms, 2)}</dd>
                <dt>Queue at gate</dt><dd className="num">{ms(sel.queue_ms, 2)}</dd>
                <dt>Server and transport</dt><dd className="num">{ms(sel.exec_ms, 2)}</dd>
                <dt>Outcome</dt><dd>{sel.ok ? <Pill tone="ok">ok</Pill> : <Pill tone="err">error</Pill>} <span className="dim">HTTP {sel.status}</span></dd>
                {sel.error && <><dt>Error</dt><dd style={{ color: 'var(--err)' }}>{sel.error}</dd></>}
              </dl>
              <p className="dim" style={{ margin: 0, fontSize: 12 }}><Activity size={12} style={{ verticalAlign: -1 }} /> Arguments and results are not recorded by the gateway.</p>
            </div>
          </aside>
        </>
      )}
    </>
  )
}
