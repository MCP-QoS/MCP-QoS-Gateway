import { useEffect } from 'react'
import { X } from 'lucide-react'
import { api } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago } from '../lib/format'
import { Empty, ErrorNote, GradePill, LoadingRows, Pill, StatusPill } from '../components/ui'

const SEV_TONE: Record<string, 'err' | 'warn' | 'accent' | undefined> = { critical: 'err', high: 'err', medium: 'warn', low: 'accent' }

/** Side panel with one server's tools and its full trust scorecard. */
export function ServerDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const d = usePoll(() => api.upstream(id), [id], { live: false })
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [onClose])
  const u = d.data?.upstream, sc = d.data?.scorecard
  return (
    <>
      <div className="scrim" style={{ background: 'transparent' }} onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="Server details">
        <div className="modal-head"><h2>{u?.name ?? 'Server'}</h2><button className="btn ghost icon sm" aria-label="Close" onClick={onClose}><X size={16} /></button></div>
        <div className="modal-body" style={{ overflowY: 'auto' }}>
          {d.error ? <ErrorNote error={d.error} onRetry={d.refresh} /> : !u ? <LoadingRows /> : (
            <>
              <dl className="kv">
                <dt>Status</dt><dd><StatusPill status={u.status} /></dd>
                <dt>Transport</dt><dd>{u.transport}</dd>
                <dt>Target</dt><dd className="mono">{u.target}</dd>
                <dt>Trust</dt><dd><GradePill grade={u.grade} /> {u.score !== null && <span className="muted num">score {u.score}/100</span>}</dd>
                <dt>Connected</dt><dd>{ago(u.added_ts)}</dd>
                <dt>Last scan</dt><dd>{ago(u.last_scan_ts)}</dd>
                {u.detail && <><dt>Detail</dt><dd>{u.detail}</dd></>}
              </dl>
              {sc?.summary && <p className="muted" style={{ margin: 0 }}>{sc.summary}</p>}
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
