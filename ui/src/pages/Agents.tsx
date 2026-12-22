import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, Grid3x3, KeyRound, Plus, Shield, Trash2, Users } from 'lucide-react'
import { api, MintedToken, Tier, TIERS } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, ms, num } from '../lib/format'
import { act, Banner, Card, Confirm, CopyCommand, Empty, ErrorNote, LoadingRows, Modal, Pill, Stat, TierLabel, Toggle, toast } from '../components/ui'

export function Agents() {
  const sessions = usePoll(() => api.sessions(), [], { intervalMs: 5000 })
  const asg = usePoll(() => api.assignments(), [], { intervalMs: 10000 })
  const reg = usePoll(() => api.agents(), [], { intervalMs: 10000 })
  const calls = usePoll(() => api.calls(2000), [], { intervalMs: 5000 })
  const diag = usePoll(() => api.diagnostics(), [], { intervalMs: 15000 })
  const [confirmEnforce, setConfirmEnforce] = useState(false)
  const [newAgent, setNewAgent] = useState(false)
  const [minted, setMinted] = useState<MintedToken | null>(null)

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
  const bindingCount = useMemo(() => Object.values(a?.bindings ?? {}).reduce((sum, m) => sum + Object.keys(m).length, 0), [a])
  const handshakeCount = useMemo(() => (sessions.data?.recent ?? []).reduce((sum, s) => sum + (s.count ?? 1), 0), [sessions.data])
  const authOn = !!diag.data?.security.agent_auth_enabled || !!reg.data?.require_auth
  const verifiedSet = useMemo(() => new Set((reg.data?.agents ?? []).filter(ag => ag.active_tokens > 0).map(ag => ag.agent_id)), [reg.data])

  const registeredAgents = reg.data?.agents ?? []
  const unusedRegistered = useMemo(() => {
    const seenNames = new Set((sessions.data?.recent ?? []).map(s => s.client))
    return registeredAgents.filter(ag => !seenNames.has(ag.agent_id) && !byAgent.has(ag.agent_id)).length
  }, [registeredAgents, sessions.data, byAgent])
  const verifiedSessions = useMemo(
    () => (sessions.data?.recent ?? []).filter(s => Boolean(s.verified || verifiedSet.has(s.client))).length,
    [sessions.data, verifiedSet],
  )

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
        <p>Precedence for every tool call: <b>1.</b> agent+tool binding below, <b>2.</b> agent default tier, <b>3.</b> client <code>X-Agent-Tier</code> header.</p>
        {diag.data && (authOn
          ? <Pill tone="ok"><KeyRound size={12} />Agent tokens enabled</Pill>
          : <Pill tone="warn">Self-reported agent names</Pill>)}
      </div>

      {diag.data && !authOn && (
        <Banner tone="info">
          <b>Agent names are unverified.</b> Clients self-report <code>X-Agent-Name</code> and <code>clientInfo.name</code> unless you enable per-agent tokens (<code>MCPQOS_AGENT_TOKENS</code> or <code>MCPQOS_AGENT_SIGNING_KEY</code>).
        </Banner>
      )}

      <div className="grid stats">
        <Stat label="Verified identities" icon={<KeyRound size={13} />} value={reg.data ? num(verifiedSet.size, 0) : '—'}
              tone={verifiedSet.size ? 'ok' : undefined}
              foot={reg.data ? `${registeredAgents.length} registered · ${unusedRegistered} unused` : 'loading registry'} />
        <Stat label="Observed clients" icon={<Users size={13} />} value={sessions.data ? num(sessions.data.n, 0) : '—'}
              foot={sessions.data ? `${verifiedSessions} verified · ${Math.max(0, sessions.data.n - verifiedSessions)} self-reported` : 'handshakes seen'} />
        <Stat label="Tool bindings" icon={<Grid3x3 size={13} />} value={a ? num(bindingCount, 0) : '—'}
              foot={a ? `${Object.keys(a.agent_defaults).length} agent default(s) · ${num(handshakeCount, 0)} handshakes` : 'loading assignments'} />
        <Stat label="Enforcement" icon={<Shield size={13} />} value={a ? (a.enforce ? 'Strict' : 'Off') : '—'}
              tone={a?.enforce ? 'warn' : undefined}
              foot={a?.enforce ? 'unbound tool calls refused' : 'all tools callable'} />
      </div>

      <Card title="Verified agent identities & tokens" sub="Issue bearer / X-Agent-Token credentials so agents cannot spoof another agent's name or priority bindings."
            actions={<div className="row" style={{ gap: 12 }}>
              {reg.data && (
                <label className="row" style={{ gap: 8 }}>
                  <span className="muted">Require agent auth</span>
                  <Toggle checked={reg.data.require_auth} label="Require agent authentication"
                          onChange={async v => { if (await act(() => api.setAgentAuthConfig({ require_auth: v }), v ? 'Strict agent authentication enabled' : 'Mixed mode enabled (registered agents still protected)')) reg.refresh() }} />
                </label>
              )}
              <button type="button" className="btn primary sm" onClick={() => setNewAgent(true)}><Plus size={13} />Register agent</button>
            </div>} flush>
        {minted && (
          <div style={{ padding: '12px 16px' }}>
            <Banner tone="info">
              <b>Token minted for <code>{minted.agent_id}</code> (shown once — copy now):</b>
              <div style={{ marginTop: 8 }}><CopyCommand text={minted.token} /></div>
              <div style={{ marginTop: 8 }}><button type="button" className="btn sm" onClick={() => setMinted(null)}>Dismiss</button></div>
            </Banner>
          </div>
        )}
        {!reg.data ? <div className="card-body"><LoadingRows rows={3} /></div> : reg.data.agents.length === 0 ? (
          <Empty icon={<KeyRound size={18} />} title="No verified agent credentials yet">
            Register an agent ID and mint an <code>X-Agent-Token</code> to verify callers and protect tier bindings from spoofing.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Agent ID</th><th>Default tier</th><th>Tokens</th><th>Last used</th><th /></tr></thead>
              <tbody>{reg.data.agents.map(ag => {
                const active = ag.tokens.filter(t => t.active)
                const lastUsed = ag.tokens.reduce((m, t) => Math.max(m, t.last_used_ts ?? 0), 0)
                return (
                  <tr key={ag.agent_id}>
                    <td><div style={{ fontWeight: 500 }} className="mono">{ag.agent_id}</div>{ag.description && <div className="dim" style={{ fontSize: 12 }}>{ag.description}</div>}</td>
                    <td>{ag.default_tier ? <TierLabel tier={ag.default_tier} /> : <span className="dim">from header</span>}</td>
                    <td>
                      <div className="stack" style={{ gap: 4 }}>
                        {ag.tokens.length === 0 ? <span className="dim">no tokens</span> : ag.tokens.map(tok => (
                          <div key={tok.id} className="row" style={{ gap: 6 }}>
                            <span className="mono" style={{ fontSize: 11 }}>{tok.prefix}…</span>
                            <Pill tone={tok.active ? 'ok' : 'outline'}>{tok.active ? tok.label : 'revoked'}</Pill>
                            {tok.active && (
                              <button type="button" className="btn ghost sm" onClick={async () => {
                                if (await act(() => api.revokeAgentToken(ag.agent_id, tok.id), `Revoked token ${tok.prefix}…`)) reg.refresh()
                              }}>Revoke</button>
                            )}
                          </div>
                        ))}
                        {active.length === 0 && ag.tokens.length > 0 && <span className="dim" style={{ fontSize: 11 }}>No active tokens</span>}
                      </div>
                    </td>
                    <td className="dim">{lastUsed ? ago(lastUsed) : 'never'}</td>
                    <td className="row" style={{ gap: 6 }}>
                      <button type="button" className="btn sm" onClick={async () => {
                        try {
                          const m = await api.mintAgentToken(ag.agent_id, { label: `key-${ag.tokens.length + 1}` })
                          setMinted(m); reg.refresh()
                        } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
                      }}><KeyRound size={12} />Mint token</button>
                      <button type="button" className="btn sm danger" onClick={async () => {
                        if (await act(() => api.deleteAgent(ag.agent_id), `Deleted agent ${ag.agent_id}`)) reg.refresh()
                      }} aria-label={`Delete ${ag.agent_id}`}><Trash2 size={12} /></button>
                    </td>
                  </tr>
                )
              })}</tbody>
            </table>
          </div>
        )}
      </Card>

      <Card flush title="Agents observed" sub="One row per client name and version that completed an MCP handshake. Activity is from the last 2,000 calls.">
        {sessions.error ? <div className="card-body"><ErrorNote error={sessions.error} onRetry={sessions.refresh} /></div>
          : !sessions.data || !asg.data ? <div className="card-body"><LoadingRows /></div>
          : sessions.data.recent.length === 0 ? (
            <Empty icon={<Users size={18} />} title="No agents yet">An agent appears here after its first MCP <code>initialize</code> through the gateway.</Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Agent</th><th>Identity</th><th>Version</th><th>Last seen</th><th className="num">Handshakes</th><th className="num">Calls</th><th className="num">Errors</th><th className="num">Mean latency</th><th>Tiers used</th><th>Default tier</th></tr></thead>
                <tbody>{sessions.data.recent.map(s => {
                  const actStats = byAgent.get(s.client)
                  const isVerified = Boolean(s.verified || verifiedSet.has(s.client))
                  return (
                    <tr key={`${s.client}/${s.version}`}>
                      <td style={{ fontWeight: 500 }}>{s.client}</td>
                      <td>{isVerified ? <Pill tone="ok"><Check size={11} />Verified</Pill> : <Pill tone="outline">Self-reported</Pill>}</td>
                      <td className="mono dim">{s.version || '—'}</td>
                      <td className="dim">{ago(s.last_seen)}</td>
                      <td className="num">{num(s.count ?? 1, 0)}</td>
                      <td className="num">{actStats ? num(actStats.n, 0) : '—'}</td>
                      <td className="num" style={{ color: actStats?.errs ? 'var(--err)' : undefined }}>{actStats ? num(actStats.errs, 0) : '—'}</td>
                      <td className="num">{actStats ? ms(actStats.total / actStats.n) : '—'}</td>
                      <td>{actStats ? <div className="row" style={{ gap: 10 }}>{TIERS.filter(t => actStats.tiers[t]).map(t => <span key={t} className={`tier tier-${t}`}>{actStats.tiers[t]}</span>)}</div> : <span className="dim">—</span>}</td>
                      <td><TierSelect value={asg.data!.agent_defaults[s.client] ?? ''} label={`Default tier for ${s.client}`} emptyLabel="from header" onChange={t => setDefault(s.client, t)} /></td>
                    </tr>
                  )
                })}</tbody>
              </table>
            </div>
          )}
      </Card>

      <Card title="Tier assignments" sub="Override the tier for a specific agent and tool. Empty cells use the agent default, then the header."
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
      {newAgent && <RegisterAgentModal onClose={() => setNewAgent(false)} onDone={async (m) => { setNewAgent(false); if (m) setMinted(m); reg.refresh(); asg.refresh() }} />}
    </>
  )
}

function RegisterAgentModal({ onClose, onDone }: { onClose: () => void; onDone: (minted: MintedToken | null) => void }) {
  const [agentId, setAgentId] = useState('')
  const [desc, setDesc] = useState('')
  const [tier, setTier] = useState<Tier | ''>('interactive')
  const [mintNow, setMintNow] = useState(true)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    setBusy(true)
    try {
      await api.upsertAgent({ agent_id: agentId.trim(), description: desc.trim(), default_tier: tier || null })
      const m = mintNow ? await api.mintAgentToken(agentId.trim(), { label: 'initial' }) : null
      toast(`Registered agent ${agentId.trim()}`)
      onDone(m)
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err'); setBusy(false) }
  }

  return (
    <Modal title="Register verified agent" onClose={onClose} footer={<>
      <button type="button" className="btn" onClick={onClose}>Cancel</button>
      <button type="button" className="btn primary" disabled={busy || !agentId.trim()} onClick={submit}>{busy ? 'Saving…' : 'Register'}</button>
    </>}>
      <label className="field" htmlFor="reg-agent-id"><span>Agent ID</span>
        <input id="reg-agent-id" name="agentId" className="input mono" autoFocus placeholder="e.g. claude-prod" value={agentId} onChange={e => setAgentId(e.target.value)} /></label>
      <label className="field" htmlFor="reg-agent-desc"><span>Description <span className="dim">(optional)</span></span>
        <input id="reg-agent-desc" name="description" className="input" placeholder="Interactive developer assistant" value={desc} onChange={e => setDesc(e.target.value)} /></label>
      <label className="field" htmlFor="reg-agent-tier"><span>Default priority tier</span>
        <select id="reg-agent-tier" name="defaultTier" className="select" value={tier} onChange={e => setTier(e.target.value as Tier | '')}>
          <option value="">From client header</option>
          {TIERS.map(t => <option key={t} value={t}>{t}</option>)}
        </select></label>
      <label className="check" htmlFor="reg-mint-now">
        <input id="reg-mint-now" name="mintNow" type="checkbox" checked={mintNow} onChange={e => setMintNow(e.target.checked)} />
        <span>Mint initial authentication token right away</span>
      </label>
    </Modal>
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
