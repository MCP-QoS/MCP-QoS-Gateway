import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, Layers, Plug, Plus, RefreshCw, Search, Server, ShieldAlert, Trash2, Wrench, X } from 'lucide-react'
import { api, Upstream } from '../lib/api'
import { useHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { ago, num } from '../lib/format'
import { act, Banner, Card, Confirm, Empty, ErrorNote, GradePill, LoadingRows, Modal, Pill, Stat, StatusPill, toast } from '../components/ui'
import { ServerDrawer } from './ServerDrawer'

export function Servers() {
  const ups = usePoll(() => api.upstreams(), [], { intervalMs: 5000 })
  const cat = usePoll(() => api.toolsCatalog(), [], { intervalMs: 10000 })
  const { last } = useHistory()
  const [adding, setAdding] = useState(false)
  const [removing, setRemoving] = useState<Upstream | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  const all = ups.data?.upstreams ?? []
  const list = all.filter(u => !q || `${u.name} ${u.target} ${u.tools.join(' ')}`.toLowerCase().includes(q.toLowerCase()))

  const readyCount = all.filter(u => u.status === 'ready').length
  const registeredTools = all.reduce((a, u) => a + u.n_tools, 0)
  const totalCatalogTools = cat.data?.n ?? registeredTools
  const usingBuiltin = !!ups.data?.legacy_target && readyCount === 0
  const attentionCount = all.filter(u => u.status === 'failed' || u.status === 'quarantined').length
  const gates = Object.values(last?.config.gates ?? {})
  const totalInFlight = gates.reduce((a, g) => a + g.in_flight, 0)
  const totalCap = gates.reduce((a, g) => a + g.capacity, 0)

  const rescan = async () => {
    setBusy(true)
    try {
      const r = await api.rescan()
      toast(r.events.length ? `Rescan found ${r.events.length} change(s): ${r.events.map(e => `${e.server} ${String(e.change).replace('_', ' ')}`).join(', ')}` : 'Rescan done: no tool definitions changed')
      ups.refresh()
    } catch (e) { toast(e instanceof Error ? e.message : String(e), 'err') }
    setBusy(false)
  }

  return (
    <>
      <div className="page-head">
        <p>MCP servers registered behind this gateway. Exposed tools are merged into one list (collisions are prefixed <code>server__tool</code>), scanned on connect, and routed through per-backend admission gates.</p>
        <div className="row">
          <button type="button" className="btn" onClick={rescan} disabled={busy || !all.length}><RefreshCw size={14} />Rescan all</button>
          <button type="button" className="btn primary" onClick={() => setAdding(true)}><Plus size={14} />Connect server</button>
        </div>
      </div>

      <div className="grid stats">
        <Stat label="Registered servers" icon={<Server size={13} />} value={ups.data ? num(all.length, 0) : '—'}
              foot={ups.data ? `${readyCount} ready${usingBuiltin ? ' · built-in active' : ''}` : 'loading registry'} />
        <Stat label="Exposed tools" icon={<Wrench size={13} />} value={ups.data ? num(totalCatalogTools, 0) : '—'}
              foot={usingBuiltin ? <><Link to="/tools" className="dim">{totalCatalogTools} via built-in target</Link></> : 'aggregated across ready servers'} />
        <Stat label="Gateway concurrency" icon={<Layers size={13} />} value={last ? `${num(totalInFlight, 0)}/${num(totalCap, 0)}` : '—'}
              foot={gates.length ? `across ${gates.length} backend gate${gates.length === 1 ? '' : 's'}` : 'no active gates yet'} />
        <Stat label="Needs attention" icon={<ShieldAlert size={13} />} value={ups.data ? num(attentionCount, 0) : '—'}
              tone={attentionCount ? 'warn' : undefined}
              foot={attentionCount ? 'quarantined or failed connect' : all.length ? 'all servers healthy' : 'no registered servers'} />
      </div>

      {usingBuiltin && (
        <Banner tone="info">
          <span><b>Built-in fallback target active:</b> Calls currently forward to <code>{ups.data!.legacy_target}</code> ({totalCatalogTools} tool{totalCatalogTools === 1 ? '' : 's'} visible in <Link to="/tools">Tool Explorer</Link>). Registering an upstream server below switches the gateway to multi-server tool routing.</span>
        </Banner>
      )}

      <Card flush title={`Servers${ups.data ? ` (${all.length})` : ''}`}
            actions={<div className="row" style={{ position: 'relative' }}><Search size={14} className="dim" style={{ position: 'absolute', left: 9 }} />
              <input id="servers-filter" name="filter" className="input sm" style={{ paddingLeft: 28, width: 220 }} placeholder="Filter by name, target or tool" value={q} onChange={e => setQ(e.target.value)} aria-label="Filter servers" /></div>}>
        {ups.error ? <div className="card-body"><ErrorNote error={ups.error} onRetry={ups.refresh} /></div>
          : !ups.data ? <div className="card-body"><LoadingRows /></div>
          : all.length === 0 ? (
            <Empty icon={<Server size={18} />} title="No MCP servers connected" action={<button type="button" className="btn primary sm" onClick={() => setAdding(true)}><Plus size={14} />Connect server</button>}>
              Add an HTTP server by URL, or a local stdio server by command (the binary must be listed in <code>MCPQOS_STDIO_ALLOWLIST</code>).
            </Empty>
          ) : list.length === 0 ? <Empty icon={<Search size={18} />} title="No server matches this filter" /> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Server</th><th>Transport</th><th>Auth</th><th>Status</th><th className="num">Tools</th><th>Trust</th><th>Last scan</th><th style={{ width: 90 }} /></tr></thead>
                <tbody>{list.map(u => (
                  <tr key={u.id} className="clickable" onClick={() => setOpen(u.id)}>
                    <td><div style={{ fontWeight: 500 }}>{u.name}</div><div className="dim mono truncate">{u.target}</div>
                      {u.detail && u.status !== 'ready' && <div style={{ color: u.status === 'failed' ? 'var(--err)' : 'var(--warn)', fontSize: 12 }} className="truncate">{u.detail}</div>}</td>
                    <td><Pill tone="outline">{u.transport}</Pill></td>
                    <td><Pill tone={u.auth?.configured ? (u.auth.status === 'ready' ? 'ok' : 'warn') : 'outline'}>{u.auth?.auth_type ?? 'none'}</Pill></td>
                    <td><StatusPill status={u.status} />{u.drift ? <> <Pill tone="warn">drift</Pill></> : null}</td>
                    <td className="num">{u.n_tools}</td>
                    <td><GradePill grade={u.grade} />{u.n_findings ? <span className="dim"> · {u.n_findings} finding{u.n_findings === 1 ? '' : 's'}</span> : null}</td>
                    <td className="dim">{ago(u.last_scan_ts ?? u.added_ts)}</td>
                    <td onClick={e => e.stopPropagation()}><button type="button" className="btn sm danger" onClick={() => setRemoving(u)} aria-label={`Disconnect ${u.name}`}><Trash2 size={13} />Remove</button></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
      </Card>

      {adding && <ConnectDialog onClose={() => setAdding(false)} onDone={() => { setAdding(false); ups.refresh() }} />}
      {removing && (
        <Confirm title={`Disconnect ${removing.name}?`} danger confirm="Disconnect" busy={busy}
                 body={<>Its {removing.n_tools} tool{removing.n_tools === 1 ? '' : 's'} disappear from the gateway's tool list at once. Agents calling them get an unknown-tool error. You can connect it again later.</>}
                 onClose={() => setRemoving(null)}
                 onConfirm={async () => { setBusy(true); await act(() => api.disconnect(removing.id), `${removing.name} disconnected`); setBusy(false); setRemoving(null); ups.refresh() }} />
      )}
      {open && <ServerDrawer id={open} onClose={() => setOpen(null)} />}
    </>
  )
}

function ConnectDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [transport, setTransport] = useState<'http' | 'stdio'>('http')
  const [name, setName] = useState('')
  const [target, setTarget] = useState('')
  const [authType, setAuthType] = useState<'none' | 'bearer' | 'headers' | 'oauth2'>('none')
  const [bearerToken, setBearerToken] = useState('')
  const [hdrKey, setHdrKey] = useState('X-API-Key')
  const [hdrVal, setHdrVal] = useState('')
  const [oauthClientId, setOauthClientId] = useState('')
  const [oauthScopes, setOauthScopes] = useState('')
  const [backendId, setBackendId] = useState('')
  const [cap, setCap] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const submit = async () => {
    setBusy(true); setErr(null)
    try {
      let auth: Record<string, unknown> | undefined
      if (transport === 'http' && authType !== 'none') {
        if (authType === 'bearer') auth = { auth_type: 'bearer', token: bearerToken.trim() }
        else if (authType === 'headers') auth = { auth_type: 'headers', headers: { [hdrKey.trim()]: hdrVal.trim() } }
        else if (authType === 'oauth2') auth = { auth_type: 'oauth2', grant_type: 'authorization_code', client_id: oauthClientId.trim(), scopes: oauthScopes.trim() }
      }
      const r = await api.connect({ transport, target: target.trim(), name: name.trim() || undefined, auth })
      if (backendId.trim() || cap.trim()) {
        await api.setUpstreamPolicy(r.upstream.name, {
          backend_id: backendId.trim() || undefined,
          admission_cap: cap.trim() ? Number(cap) : undefined,
        }).catch(() => {})
      }
      if (r.upstream.status === 'failed') { setErr(r.upstream.detail ?? 'The server did not complete the MCP handshake.'); setBusy(false); return }
      toast(`${r.upstream.name} connected: ${r.upstream.n_tools} tools${r.upstream.status === 'quarantined' ? ' (quarantined by the trust scan)' : ''}`)
      onDone()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); setBusy(false) }
  }
  return (
    <Modal title="Connect an MCP server" onClose={onClose} footer={<>
      <button type="button" className="btn" onClick={onClose}><X size={14} />Cancel</button>
      <button type="button" className="btn primary" disabled={busy || !target.trim()} onClick={submit}><Plug size={14} />{busy ? 'Connecting…' : 'Connect'}</button>
    </>}>
      <div className="choice-grid" role="group" aria-label="Transport">
        <button type="button" className="choice-card" aria-pressed={transport === 'http'} onClick={() => setTransport('http')}>
          <strong>HTTP (URL) {transport === 'http' && <Check size={14} />}</strong>
          <span>Streamable-HTTP MCP endpoint</span>
        </button>
        <button type="button" className="choice-card" aria-pressed={transport === 'stdio'} onClick={() => setTransport('stdio')}>
          <strong>stdio (command) {transport === 'stdio' && <Check size={14} />}</strong>
          <span>Local allowlisted subprocess</span>
        </button>
      </div>
      <label className="field"><span>{transport === 'http' ? 'Server URL' : 'Command'}</span>
        <input id="connect-target" name="target" className="input mono" autoFocus value={target} onChange={e => setTarget(e.target.value)}
               placeholder={transport === 'http' ? 'https://example.com/mcp' : 'npx -y @modelcontextprotocol/server-filesystem /path'}
               onKeyDown={e => { if (e.key === 'Enter' && target.trim()) submit() }} />
        <span className="hint">{transport === 'http'
          ? 'Private and link-local addresses are refused unless allowed by the gateway.'
          : 'Runs without a shell. Program must appear in MCPQOS_STDIO_ALLOWLIST.'}</span>
      </label>
      <div className="grid two">
        <label className="field"><span>Name <span className="dim">(optional)</span></span>
          <input id="connect-name" name="name" className="input" value={name} onChange={e => setName(e.target.value)} placeholder="Prefix, e.g. github" /></label>
        <label className="field"><span>Backend gate ID <span className="dim">(optional)</span></span>
          <input id="connect-backend-id" name="backendId" className="input mono" value={backendId} onChange={e => setBackendId(e.target.value)} placeholder="upstream:github" /></label>
      </div>
      <label className="field"><span>Admission cap <span className="dim">(optional slots)</span></span>
        <input id="connect-cap" name="cap" className="input num" type="number" min={1} value={cap} onChange={e => setCap(e.target.value)} placeholder="Default gate concurrency (e.g. 8)" />
      </label>
      {transport === 'http' && (
        <div className="stack" style={{ gap: 10, paddingTop: 8, borderTop: '1px solid var(--border)' }}>
          <div className="nav-label" style={{ padding: 0 }}>Upstream authentication</div>
          <select id="connect-auth-type" name="authType" className="select sm" aria-label="Authentication mode" value={authType} onChange={e => setAuthType(e.target.value as typeof authType)}>
            <option value="none">No authentication</option>
            <option value="bearer">Bearer token (or env:VAR_NAME)</option>
            <option value="headers">Custom HTTP header</option>
            <option value="oauth2">OAuth 2.0 (configure PKCE in drawer)</option>
          </select>
          {authType === 'bearer' && (
            <label className="field"><span>Bearer token or <code>env:VAR_NAME</code></span>
              <input id="connect-bearer-token" name="bearerToken" className="input mono" type="password" autoComplete="off" value={bearerToken} onChange={e => setBearerToken(e.target.value)} placeholder="env:GITHUB_TOKEN or token" />
            </label>
          )}
          {authType === 'headers' && (
            <div className="grid two">
              <label className="field"><span>Header name</span><input id="connect-hdr-key" name="hdrKey" className="input mono" value={hdrKey} onChange={e => setHdrKey(e.target.value)} /></label>
              <label className="field"><span>Value or <code>env:VAR_NAME</code></span><input id="connect-hdr-val" name="hdrVal" className="input mono" type="password" value={hdrVal} onChange={e => setHdrVal(e.target.value)} /></label>
            </div>
          )}
          {authType === 'oauth2' && (
            <div className="grid two">
              <label className="field"><span>Client ID <span className="dim">(optional if DCR)</span></span><input id="connect-oauth-cid" name="oauthClientId" className="input mono" value={oauthClientId} onChange={e => setOauthClientId(e.target.value)} /></label>
              <label className="field"><span>Scopes</span><input id="connect-oauth-scopes" name="oauthScopes" className="input mono" value={oauthScopes} onChange={e => setOauthScopes(e.target.value)} placeholder="read:tools" /></label>
            </div>
          )}
        </div>
      )}
      {err && <Banner tone="err"><b>Not connected.</b> {err}</Banner>}
    </Modal>
  )
}
