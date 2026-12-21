import { useState } from 'react'
import { Plug, Plus, RefreshCw, Search, Server, Trash2, X } from 'lucide-react'
import { api, Upstream } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago } from '../lib/format'
import { act, Banner, Card, Confirm, Empty, ErrorNote, GradePill, LoadingRows, Modal, Pill, Segmented, StatusPill, toast } from '../components/ui'
import { ServerDrawer } from './ServerDrawer'

export function Servers() {
  const ups = usePoll(() => api.upstreams(), [], { intervalMs: 5000 })
  const [adding, setAdding] = useState(false)
  const [removing, setRemoving] = useState<Upstream | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  const list = (ups.data?.upstreams ?? []).filter(u => !q || `${u.name} ${u.target} ${u.tools.join(' ')}`.toLowerCase().includes(q.toLowerCase()))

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
        <p>Every MCP server the gateway fronts. Agents see one combined tool list (a tool name two servers share is prefixed <code>server__tool</code> for the second one), and every call is queued by tier before it reaches its server.</p>
        <div className="row">
          <button className="btn" onClick={rescan} disabled={busy || !ups.data?.upstreams.length}><RefreshCw size={14} />Rescan all</button>
          <button className="btn primary" onClick={() => setAdding(true)}><Plus size={14} />Connect server</button>
        </div>
      </div>

      {ups.data?.legacy_target && (
        <Banner>No servers are registered, so calls go to the built-in target <code>{ups.data.legacy_target}</code>. Connecting a server switches the gateway to routing by tool name.</Banner>
      )}

      <Card flush title={`Servers${ups.data ? ` (${ups.data.upstreams.length})` : ''}`}
            actions={<div className="row" style={{ position: 'relative' }}><Search size={14} className="dim" style={{ position: 'absolute', left: 9 }} />
              <input className="input sm" style={{ paddingLeft: 28, width: 220 }} placeholder="Filter by name, target or tool" value={q} onChange={e => setQ(e.target.value)} aria-label="Filter servers" /></div>}>
        {ups.error ? <div className="card-body"><ErrorNote error={ups.error} onRetry={ups.refresh} /></div>
          : !ups.data ? <div className="card-body"><LoadingRows /></div>
          : ups.data.upstreams.length === 0 ? (
            <Empty icon={<Server size={18} />} title="No MCP servers connected" action={<button className="btn primary sm" onClick={() => setAdding(true)}><Plus size={14} />Connect server</button>}>
              Add an HTTP server by URL, or a local stdio server by command (it must be on the gateway's <code>MCPQOS_STDIO_ALLOWLIST</code>).
            </Empty>
          ) : list.length === 0 ? <Empty icon={<Search size={18} />} title="No server matches this filter" /> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Server</th><th>Transport</th><th>Status</th><th className="num">Tools</th><th>Trust</th><th>Last scan</th><th style={{ width: 90 }} /></tr></thead>
                <tbody>{list.map(u => (
                  <tr key={u.id} className="clickable" onClick={() => setOpen(u.id)}>
                    <td><div style={{ fontWeight: 500 }}>{u.name}</div><div className="dim mono truncate">{u.target}</div>
                      {u.detail && u.status !== 'ready' && <div style={{ color: u.status === 'failed' ? 'var(--err)' : 'var(--warn)', fontSize: 12 }} className="truncate">{u.detail}</div>}</td>
                    <td><Pill tone="outline">{u.transport}</Pill></td>
                    <td><StatusPill status={u.status} />{u.drift ? <> <Pill tone="warn">drift</Pill></> : null}</td>
                    <td className="num">{u.n_tools}</td>
                    <td><GradePill grade={u.grade} />{u.n_findings ? <span className="dim"> · {u.n_findings} finding{u.n_findings === 1 ? '' : 's'}</span> : null}</td>
                    <td className="dim">{ago(u.last_scan_ts ?? u.added_ts)}</td>
                    <td onClick={e => e.stopPropagation()}><button className="btn sm danger" onClick={() => setRemoving(u)} aria-label={`Disconnect ${u.name}`}><Trash2 size={13} />Remove</button></td>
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
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const submit = async () => {
    setBusy(true); setErr(null)
    try {
      const r = await api.connect({ transport, target: target.trim(), name: name.trim() || undefined })
      if (r.upstream.status === 'failed') { setErr(r.upstream.detail ?? 'The server did not complete the MCP handshake.'); setBusy(false); return }
      toast(`${r.upstream.name} connected: ${r.upstream.n_tools} tools${r.upstream.status === 'quarantined' ? ' (quarantined by the trust scan)' : ''}`)
      onDone()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); setBusy(false) }
  }
  return (
    <Modal title="Connect an MCP server" onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}><X size={14} />Cancel</button>
      <button className="btn primary" disabled={busy || !target.trim()} onClick={submit}><Plug size={14} />{busy ? 'Connecting…' : 'Connect'}</button>
    </>}>
      <Segmented label="Transport" value={transport} onChange={setTransport} options={[{ value: 'http', label: 'HTTP (URL)' }, { value: 'stdio', label: 'stdio (command)' }]} />
      <label className="field"><span>{transport === 'http' ? 'Server URL' : 'Command'}</span>
        <input className="input mono" autoFocus value={target} onChange={e => setTarget(e.target.value)}
               placeholder={transport === 'http' ? 'https://example.com/mcp' : 'npx -y @modelcontextprotocol/server-filesystem /path'}
               onKeyDown={e => { if (e.key === 'Enter' && target.trim()) submit() }} />
        <span className="hint">{transport === 'http'
          ? 'Streamable HTTP endpoint. Private and link-local addresses are refused unless the gateway allows them.'
          : 'Runs on the gateway machine. The program must be listed in MCPQOS_STDIO_ALLOWLIST, or the gateway refuses it.'}</span>
      </label>
      <label className="field"><span>Name <span className="dim">(optional)</span></span>
        <input className="input" value={name} onChange={e => setName(e.target.value)} placeholder="Prefix for this server's tools, e.g. github" /></label>
      {err && <Banner tone="err"><b>Not connected.</b> {err}</Banner>}
    </Modal>
  )
}
