import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Grid3x3, Users } from 'lucide-react'
import { api, Tier, TIERS } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, ms, num } from '../lib/format'
import { act, Banner, Card, Confirm, Empty, ErrorNote, LoadingRows, Pill, TierLabel, Toggle } from '../components/ui'

export function Agents() {
  const sessions = usePoll(() => api.sessions(), [], { intervalMs: 5000 })
  const asg = usePoll(() => api.assignments(), [], { intervalMs: 10000 })
  const calls = usePoll(() => api.calls(2000), [], { intervalMs: 5000 })
  const [confirmEnforce, setConfirmEnforce] = useState(false)

  // Per-agent activity from the calls the gateway recorded (last 2,000).
  const byAgent = useMemo(() => {
    const m = new Map<string, { n: number; errs: number; total: number; tiers: Record<string, number>; last: number }>()
    for (const c of calls.data?.calls ?? []) {
      const a = m.get(c.agent) ?? { n: 0, errs: 0, total: 0, tiers: {}, last: 0 }
      a.n++; a.total += c.total_ms; if (!c.ok) a.errs++
      a.tiers[c.tier] = (a.tiers[c.tier] ?? 0) + 1; a.last = Math.max(a.last, c.ts)
      m.set(c.agent, a)
    }
    return m
  }, [calls.data])

  const a = asg.data
  const agents = useMemo(() => Array.from(new Set([...(a?.agents ?? []), ...Object.keys(a?.bindings ?? {}), ...Object.keys(a?.agent_defaults ?? {})])).sort(), [a])

  const setDefault = async (agent: string, tier: Tier | '') => {
    const next = { ...(a?.agent_defaults ?? {}) }
    if (tier) next[agent] = tier; else delete next[agent]
    if (await act(() => api.setAssignmentConfig({ agent_defaults: next }), tier ? `${agent} now defaults to ${tier}` : `Default tier cleared for ${agent}`)) asg.refresh()
  }
  const setBinding = async (agent: string, tool: string, tier: Tier | '') => {
    if (await act(() => api.setBinding(agent, tool, tier || null), tier ? `${agent} → ${tool}: ${tier}` : `Binding cleared: ${agent} → ${tool}`)) asg.refresh()
  }
  const setEnforce = async (v: boolean) => {
    if (await act(() => api.setAssignmentConfig({ enforce: v }), v ? 'Enforcement on: agents may call only tools bound to them' : 'Enforcement off')) asg.refresh()
    setConfirmEnforce(false)
  }

  return (
    <>
      <div className="page-head">
        <p>Each tool call runs in one of three tiers. The tier comes from the client's <code>X-Agent-Tier</code> header unless you set one here: a binding for an agent and tool wins, then the agent's default. Agent names are what each client reports in its MCP handshake; they are not authenticated.</p>
      </div>

      <Card flush title="Agents seen" sub="One row per client name and version that completed an MCP handshake. Activity is from the last 2,000 calls.">
        {sessions.error ? <div className="card-body"><ErrorNote error={sessions.error} onRetry={sessions.refresh} /></div>
          : !sessions.data || !asg.data ? <div className="card-body"><LoadingRows /></div>
          : sessions.data.recent.length === 0 ? (
            <Empty icon={<Users size={18} />} title="No agents yet">An agent appears here after its first MCP <code>initialize</code> through the gateway.</Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Agent</th><th>Version</th><th>Last seen</th><th className="num">Handshakes</th><th className="num">Calls</th><th className="num">Errors</th><th className="num">Mean latency</th><th>Tiers used</th><th>Default tier</th></tr></thead>
                <tbody>{sessions.data.recent.map(s => {
                  const act = byAgent.get(s.client)
                  return (
                    <tr key={`${s.client}/${s.version}`}>
                      <td style={{ fontWeight: 500 }}>{s.client}</td>
                      <td className="mono dim">{s.version || '—'}</td>
                      <td className="dim">{ago(s.last_seen)}</td>
                      <td className="num">{num(s.count ?? 1, 0)}</td>
                      <td className="num">{act ? num(act.n, 0) : '—'}</td>
                      <td className="num" style={{ color: act?.errs ? 'var(--err)' : undefined }}>{act ? num(act.errs, 0) : '—'}</td>
                      <td className="num">{act ? ms(act.total / act.n) : '—'}</td>
                      <td>{act ? <div className="row" style={{ gap: 10 }}>{TIERS.filter(t => act.tiers[t]).map(t => <span key={t} className={`tier tier-${t}`}>{act.tiers[t]}</span>)}</div> : <span className="dim">—</span>}</td>
                      <td><TierSelect value={asg.data!.agent_defaults[s.client] ?? ''} label={`Default tier for ${s.client}`} emptyLabel="from header" onChange={t => setDefault(s.client, t)} /></td>
                    </tr>
                  )
                })}</tbody>
              </table>
            </div>
          )}
      </Card>

      <Card title="Tier assignments" sub="Pick a tier for a specific agent and tool. Empty cells use the agent's default, then the header."
            actions={a && <label className="row" style={{ gap: 8 }}><span className="muted">Only allow bound tools</span>
              <Toggle checked={a.enforce} label="Only allow bound tools" onChange={v => v ? setConfirmEnforce(true) : setEnforce(false)} /></label>} flush>
        {asg.error ? <div className="card-body"><ErrorNote error={asg.error} onRetry={asg.refresh} /></div>
          : !a ? <div className="card-body"><LoadingRows /></div>
          : agents.length === 0 || a.tools.length === 0 ? (
            <Empty icon={<Grid3x3 size={18} />} title={agents.length === 0 ? 'No agents to assign yet' : 'No tools to assign yet'}>
              The grid needs at least one agent that has connected and one server with tools.
            </Empty>
          ) : (
            <>
              {a.enforce && <div style={{ padding: '0 16px 12px' }}><Banner tone="warn"><b>Enforcement is on.</b> Every agent can call only the tools bound to it in this grid; any other call is refused, including all calls from agents with no bindings.</Banner></div>}
              <div className="table-wrap" style={{ maxHeight: 520 }}>
                <table className="table matrix">
                  <thead><tr><th>Agent \ tool</th>{a.tools.map(t => <th key={t} className="mono" style={{ textTransform: 'none', letterSpacing: 0 }}>{t}</th>)}</tr></thead>
                  <tbody>{agents.map(ag => (
                    <tr key={ag}>
                      <td style={{ fontWeight: 500, whiteSpace: 'nowrap' }}>{ag}{a.agent_defaults[ag] && <div className="dim" style={{ fontSize: 11, fontWeight: 400 }}>default {a.agent_defaults[ag]}</div>}</td>
                      {a.tools.map(t => (
                        <td key={t}><TierSelect value={a.bindings[ag]?.[t] ?? ''} label={`Tier for ${ag} calling ${t}`} emptyLabel="—" onChange={v => setBinding(ag, t, v)} /></td>
                      ))}
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            </>
          )}
      </Card>

      <Card title="What the tiers mean">
        <div className="grid three">
          {([['interactive', 'A person is waiting on the answer. Highest scheduling weight.'], ['batch', 'Agent work that should finish soon but can queue behind interactive calls.'], ['background', 'Indexing, crawling and other bulk work. Runs on spare capacity.']] as const).map(([t, d]) => (
            <div key={t} className="stack" style={{ gap: 4 }}><TierLabel tier={t} /><span className="muted">{d}</span></div>
          ))}
        </div>
        <p className="dim" style={{ margin: '12px 0 0' }}>Tier weights are set on the <Link to="/settings">Settings</Link> page. {a?.updated ? <>Assignments last changed {ago(a.updated)}.</> : null}</p>
      </Card>

      {confirmEnforce && (
        <Confirm title="Only allow bound tools?" confirm="Turn on" onClose={() => setConfirmEnforce(false)} onConfirm={() => setEnforce(true)}
                 body={<>Every agent will be able to call only the tools bound to it in the grid. Calls to any other tool are refused, and an agent with no bindings can call nothing. <Pill tone="warn">Takes effect immediately</Pill></>} />
      )}
    </>
  )
}

function TierSelect(props: { value: Tier | ''; label: string; emptyLabel: string; onChange: (t: Tier | '') => void }) {
  return (
    <select className="select sm" aria-label={props.label} value={props.value}
            style={props.value ? { color: `var(--tier-${props.value})`, fontWeight: 500 } : { color: 'var(--text-dim)' }}
            onChange={e => props.onChange(e.target.value as Tier | '')}>
      <option value="">{props.emptyLabel}</option>
      {TIERS.map(t => <option key={t} value={t}>{t}</option>)}
    </select>
  )
}
