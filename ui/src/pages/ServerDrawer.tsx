import { useEffect, useState } from 'react'
import { ExternalLink, KeyRound, Play, Save, X } from 'lucide-react'
import { api, TIERS, Tier } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago } from '../lib/format'
import { act, Banner, Card, Empty, ErrorNote, GradePill, LoadingRows, Pill, StatusPill, toast } from '../components/ui'

const SEV_TONE: Record<string, 'err' | 'warn' | 'accent' | undefined> = { critical: 'err', high: 'err', medium: 'warn', low: 'accent' }

/** Side panel with one server's tools, auth controls, backend policy, and full trust scorecard. */
export function ServerDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const d = usePoll(() => api.upstream(id), [id], { live: false })
  const pol = usePoll(() => api.policies(), [id], { live: false })
  const [authType, setAuthType] = useState<'none' | 'bearer' | 'headers' | 'oauth2'>('none')
  const [secretVal, setSecretVal] = useState('')
  const [hdrName, setHdrName] = useState('X-API-Key')
  const [oauthClientId, setOauthClientId] = useState('')
  const [oauthScopes, setOauthScopes] = useState('')
  const [backendId, setBackendId] = useState('')
  const [cap, setCap] = useState('')
  const [defaultTier, setDefaultTier] = useState<Tier | ''>('')
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<string | null>(null)

  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [onClose])

  const u = d.data?.upstream, sc = d.data?.scorecard
  useEffect(() => {
    if (u?.auth?.auth_type) setAuthType(u.auth.auth_type)
    if (u?.name && pol.data?.upstreams?.[u.name]) {
      const p = pol.data.upstreams[u.name]
      setBackendId(p.backend_id ?? '')
      setCap(p.admission_cap ? String(p.admission_cap) : '')
      setDefaultTier(p.default_tier ?? '')
    }
  }, [u, pol.data])

  const runTest = async () => {
    if (!u) return
    setTesting(true); setTestResult(null)
    try {
      const res = await api.testUpstream(u.id)
      setTestResult(res.ok ? `OK · ${res.n_tools ?? 0} tools in ${res.latency_ms ?? 0} ms` : (res.error ?? 'Failed'))
    } catch (e) { setTestResult(e instanceof Error ? e.message : String(e)) }
    setTesting(false)
  }

  const saveAuth = async () => {
    if (!u) return
    let body: Record<string, unknown> = { auth_type: authType }
    if (authType === 'bearer') body = { auth_type: 'bearer', token: secretVal.trim() }
    else if (authType === 'headers') body = { auth_type: 'headers', headers: { [hdrName.trim()]: secretVal.trim() } }
    else if (authType === 'oauth2') body = { auth_type: 'oauth2', grant_type: 'authorization_code', client_id: oauthClientId.trim(), scopes: oauthScopes.trim() }
    if (await act(() => api.configureUpstreamAuth(u.id, body), `Authentication saved for ${u.name}`)) {
      setSecretVal('')
      d.refresh()
    }
  }

  const startOAuth = async () => {
    if (!u) return
    try {
      const r = await api.startUpstreamOAuth(u.id)
      window.open(r.authorization_url, 'mcpqos-oauth', 'width=640,height=720')
      const onMsg = (ev: MessageEvent) => {
        if (ev.data?.type === 'mcpqos-oauth-complete') {
          toast('OAuth authorization complete')
          d.refresh()
          window.removeEventListener('message', onMsg)
        }
      }
      window.addEventListener('message', onMsg)
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
  }

  const savePolicy = async () => {
    if (!u) return
    if (await act(() => api.setUpstreamPolicy(u.name, {
      backend_id: backendId.trim() || undefined,
      admission_cap: cap.trim() ? Number(cap) : undefined,
      default_tier: defaultTier || undefined,
    }), `Backend policy saved for ${u.name}`)) {
      pol.refresh()
    }
  }

  return (
    <>
      <div className="scrim" style={{ background: 'transparent' }} onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="Server details">
        <div className="modal-head"><h2>{u?.name ?? 'Server'}</h2><button type="button" className="btn ghost icon sm" aria-label="Close" onClick={onClose}><X size={16} /></button></div>
        <div className="modal-body" style={{ overflowY: 'auto' }}>
          {d.error ? <ErrorNote error={d.error} onRetry={d.refresh} /> : !u ? <LoadingRows /> : (
            <>
              <dl className="kv">
                <dt>Status</dt><dd><StatusPill status={u.status} /></dd>
                <dt>Transport</dt><dd>{u.transport}</dd>
                <dt>Target</dt><dd className="mono">{u.target}</dd>
                <dt>Auth</dt><dd><Pill tone={u.auth?.configured ? (u.auth.status === 'ready' ? 'ok' : 'warn') : 'outline'}>{u.auth?.auth_type ?? 'none'}</Pill> {u.auth?.status && u.auth.status !== 'none' && <span className="dim">({u.auth.status})</span>}</dd>
                <dt>Trust</dt><dd><GradePill grade={u.grade} /> {u.score !== null && <span className="muted num">score {u.score}/100</span>}</dd>
                <dt>Connected</dt><dd>{ago(u.added_ts)}</dd>
                <dt>Last scan</dt><dd>{ago(u.last_scan_ts)}</dd>
                {u.detail && <><dt>Detail</dt><dd>{u.detail}</dd></>}
              </dl>

              <div className="row" style={{ gap: 8 }}>
                <button type="button" className="btn sm" disabled={testing} onClick={runTest}><Play size={12} />{testing ? 'Testing…' : 'Test connection'}</button>
                {testResult && <span className="dim mono" style={{ fontSize: 12 }}>{testResult}</span>}
              </div>

              {u.transport === 'http' && (
                <Card title={<span className="row" style={{ gap: 6 }}><KeyRound size={14} />Upstream credentials</span>} sub="Stored with 0600 permissions; secrets are never returned to the console.">
                  <div className="stack" style={{ gap: 10 }}>
                    <select id="drawer-auth-type" name="authType" className="select sm" aria-label="Upstream auth type" value={authType} onChange={e => setAuthType(e.target.value as typeof authType)}>
                      <option value="none">No authentication</option>
                      <option value="bearer">Bearer token / env:VAR</option>
                      <option value="headers">Custom header / env:VAR</option>
                      <option value="oauth2">OAuth 2.0 (PKCE)</option>
                    </select>
                    {authType === 'bearer' && (
                      <input id="drawer-bearer" name="bearer" className="input sm mono" type="password" placeholder="New bearer token or env:VAR_NAME" value={secretVal} onChange={e => setSecretVal(e.target.value)} />
                    )}
                    {authType === 'headers' && (
                      <div className="grid two">
                        <input id="drawer-hdr-name" name="hdrName" className="input sm mono" placeholder="Header name" value={hdrName} onChange={e => setHdrName(e.target.value)} />
                        <input id="drawer-hdr-val" name="hdrVal" className="input sm mono" type="password" placeholder="Value or env:VAR" value={secretVal} onChange={e => setSecretVal(e.target.value)} />
                      </div>
                    )}
                    {authType === 'oauth2' && (
                      <div className="grid two">
                        <input id="drawer-oauth-cid" name="oauthClientId" className="input sm mono" placeholder="Client ID (optional if DCR)" value={oauthClientId} onChange={e => setOauthClientId(e.target.value)} />
                        <input id="drawer-oauth-scopes" name="oauthScopes" className="input sm mono" placeholder="Scopes (space separated)" value={oauthScopes} onChange={e => setOauthScopes(e.target.value)} />
                      </div>
                    )}
                    <div className="row">
                      <button type="button" className="btn sm primary" onClick={saveAuth}><Save size={12} />Save credentials</button>
                      {authType === 'oauth2' && (
                        <button type="button" className="btn sm" onClick={startOAuth}><ExternalLink size={12} />Authorize OAuth</button>
                      )}
                    </div>
                  </div>
                </Card>
              )}

              <Card title="Backend & QoS policy" sub="Map this server to an isolated or shared admission gate.">
                <div className="stack" style={{ gap: 10 }}>
                  <div className="grid two">
                    <label className="field" htmlFor="drawer-backend-id"><span>Backend gate ID</span>
                      <input id="drawer-backend-id" name="backendId" className="input sm mono" placeholder={`upstream:${u.name.toLowerCase()}`} value={backendId} onChange={e => setBackendId(e.target.value)} /></label>
                    <label className="field" htmlFor="drawer-cap"><span>Admission cap</span>
                      <input id="drawer-cap" name="cap" className="input sm num" type="number" min={1} placeholder="default" value={cap} onChange={e => setCap(e.target.value)} /></label>
                  </div>
                  <label className="field" htmlFor="drawer-default-tier"><span>Fallback default tier</span>
                    <select id="drawer-default-tier" name="defaultTier" className="select sm" value={defaultTier} onChange={e => setDefaultTier(e.target.value as Tier | '')}>
                      <option value="">Use client header</option>
                      {TIERS.map(t => <option key={t} value={t}>{t}</option>)}
                    </select>
                  </label>
                  <button type="button" className="btn sm" onClick={savePolicy}><Save size={12} />Save policy</button>
                </div>
              </Card>

              {sc?.summary && <Banner tone="info">{sc.summary}</Banner>}
              <div>
                <div className="nav-label" style={{ padding: '0 0 6px' }}>Findings ({sc?.findings.length ?? 0})</div>
                {!sc || sc.findings.length === 0 ? <p className="muted" style={{ margin: 0 }}>The scan found nothing in this server's tool definitions.</p> : (
                  <div className="stack">{sc.findings.map((f, i) => (
                    <div key={i} className="card" style={{ padding: 10 }}>
                      <div className="row between"><span className="mono">{f.tool || '(server)'}</span><Pill tone={SEV_TONE[f.severity]}>{f.severity}</Pill></div>
                      <div style={{ marginTop: 4 }}>{f.message}</div>
                      {f.evidence && <div className="mono dim" style={{ marginTop: 4, fontSize: 11, overflowWrap: 'anywhere' }}>{f.evidence}</div>}
                    </div>
                  ))}</div>
                )}
              </div>
              <div>
                <div className="nav-label" style={{ padding: '0 0 6px' }}>Tools ({u.n_tools})</div>
                {u.tools.length === 0 ? <Empty icon={<X size={16} />} title="No tools">{u.status === 'quarantined' ? 'Tools are withheld while the server is quarantined.' : 'This server listed no tools.'}</Empty> : (
                  <div className="row" style={{ gap: 6 }}>{u.tools.map(t => <span key={t} className="pill outline mono">{t}</span>)}</div>
                )}
              </div>
            </>
          )}
        </div>
      </aside>
    </>
  )
}
