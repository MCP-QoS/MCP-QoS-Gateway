import { useState } from 'react'
import { CheckCircle2, CircleDashed, Clipboard, Play, XCircle } from 'lucide-react'
import { api } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, duration } from '../lib/format'
import { Card, ErrorNote, LoadingRows, Pill, toast } from '../components/ui'

type Check = { name: string; ok: boolean | null; detail: string; ms?: number }

async function timed<T>(fn: () => Promise<T>): Promise<[T, number]> {
  const t = performance.now(); const r = await fn(); return [r, performance.now() - t]
}

export function Diagnostics() {
  const d = usePoll(() => api.diagnostics(), [], { intervalMs: 10000 })
  const [checks, setChecks] = useState<Check[] | null>(null)
  const [running, setRunning] = useState(false)

  const run = async () => {
    setRunning(true)
    const out: Check[] = []
    const step = async (name: string, fn: () => Promise<string>) => {
      try { const [detail, t] = await timed(fn); out.push({ name, ok: true, detail, ms: t }) }
      catch (e) { out.push({ name, ok: false, detail: e instanceof Error ? e.message : String(e) }) }
      setChecks([...out])
    }
    await step('Gateway health (/healthz)', async () => { const h = await api.health(); return `status ${h.status}` })
    await step('Management API (/control/state)', async () => { const s = await api.state(5); return `${Object.keys(s.config.gates).length} gates, QoS ${s.config.qos_enabled ? 'on' : 'off'}` })
    await step('Trust log (/trust/state)', async () => { const t = await api.trust(1); return t.trust_enabled ? `mode ${t.mode}` : 'per-call inspection off' })
    let ups: Awaited<ReturnType<typeof api.upstreams>> | null = null
    await step('Server registry (/control/upstreams)', async () => { ups = await api.upstreams(); return `${ups.upstreams.length} registered` })
    for (const u of (ups as Awaited<ReturnType<typeof api.upstreams>> | null)?.upstreams ?? []) {
      out.push({ name: `Server ${u.name}`, ok: u.status === 'ready' ? true : u.status === 'failed' ? false : null,
                 detail: `${u.status}${u.detail ? `: ${u.detail}` : ''} · ${u.n_tools} tools · scanned ${ago(u.last_scan_ts ?? u.added_ts)}` })
      setChecks([...out])
    }
    setRunning(false)
  }

  const copy = () => {
    if (!d.data) return
    const report = { generated: new Date().toISOString(), console: window.location.origin, gateway: d.data, checks }
    navigator.clipboard?.writeText(JSON.stringify(report, null, 2)).then(() => toast('Diagnostics copied (no secrets included)'))
  }

  const x = d.data
  return (
    <>
      <div className="page-head">
        <p>What this gateway is running with, and a quick end-to-end check from this browser. Secrets are shown as set or not set, never their values.</p>
        <div className="row">
          <button className="btn" onClick={copy} disabled={!x}><Clipboard size={14} />Copy report</button>
          <button className="btn primary" onClick={run} disabled={running}><Play size={14} />{running ? 'Running…' : 'Run checks'}</button>
        </div>
      </div>

      {d.error && <ErrorNote error={d.error} onRetry={d.refresh} />}

      {checks && (
        <Card flush title="Checks" sub="Run from this browser through the same API the console uses">
          <div className="table-wrap"><table className="table">
            <thead><tr><th style={{ width: 36 }} /><th>Check</th><th>Result</th><th className="num">Time</th></tr></thead>
            <tbody>{checks.map(c => (
              <tr key={c.name}>
                <td>{c.ok === true ? <CheckCircle2 size={16} color="var(--ok)" /> : c.ok === false ? <XCircle size={16} color="var(--err)" /> : <CircleDashed size={16} color="var(--warn)" />}</td>
                <td style={{ fontWeight: 500 }}>{c.name}</td><td className="muted">{c.detail}</td><td className="num dim">{c.ms !== undefined ? `${c.ms.toFixed(0)} ms` : ''}</td>
              </tr>
            ))}</tbody>
          </table></div>
        </Card>
      )}

      {!x ? (!d.error && <Card><LoadingRows rows={6} /></Card>) : (
        <div className="grid three">
          <Card title="Gateway">
            <dl className="kv">
              <dt>Version</dt><dd className="mono">{x.version}</dd>
              <dt>Up for</dt><dd>{duration(x.uptime_s)}</dd>
              <dt>Started</dt><dd>{new Date(x.started_ts * 1000).toLocaleString()}</dd>
              <dt>Python</dt><dd className="mono">{x.python}{x.executable_is_venv ? ' (virtualenv)' : ''}</dd>
              <dt>Platform</dt><dd className="mono">{x.platform}</dd>
              <dt>Routing</dt><dd>{x.legacy_target ? <>built-in target <code>{x.legacy_target}</code></> : `${x.counts.upstreams} registered server(s)`}</dd>
            </dl>
          </Card>
          <Card title="Features">
            <dl className="kv">
              <dt>QoS scheduling</dt><dd><OnOff v={x.qos_enabled} /></dd>
              <dt>Trust layer</dt><dd><OnOff v={x.trust_enabled} />{x.trust_enabled && <span className="muted"> · {x.trust_mode}</span>}</dd>
              <dt>Token bucket</dt><dd><OnOff v={x.token_bucket} /></dd>
              <dt>Tasks</dt><dd className="mono">{x.tasks_mode}</dd>
              <dt>Controller</dt><dd>{x.controller.config_updates ? `${x.controller.config_updates} changes, last ${ago(x.controller.last_update_ts)}` : 'no changes received'}</dd>
              <dt>MCP versions</dt><dd className="mono" style={{ fontSize: 11 }}>{[...x.protocol_versions.modern, ...x.protocol_versions.legacy].join(', ')}</dd>
            </dl>
          </Card>
          <Card title="Security">
            <dl className="kv">
              <dt>Management token</dt><dd>{x.security.admin_token_set ? <Pill tone="ok">set</Pill> : <Pill>not set</Pill>}</dd>
              <dt>Local access</dt><dd>{x.security.admin_loopback_allowed ? 'allowed without token' : 'token required'}</dd>
              <dt>stdio allowlist</dt><dd>{x.security.stdio_allowlist.length ? <span className="mono">{x.security.stdio_allowlist.join(', ')}</span> : <span className="muted">empty: stdio servers refused</span>}</dd>
              <dt>Private upstreams</dt><dd>{x.security.upstream_private_allowed ? <Pill tone="warn">allowed</Pill> : 'refused'}</dd>
              <dt>Extra origins</dt><dd>{x.security.extra_origins}</dd>
            </dl>
          </Card>
          <Card title="In memory">
            <dl className="kv">
              <dt>Agents seen</dt><dd className="num">{x.counts.sessions}</dd>
              <dt>Calls recorded</dt><dd className="num">{x.counts.calls_recorded} <span className="dim">(last 2,000)</span></dd>
              <dt>Telemetry rows</dt><dd className="num">{x.counts.window_rows}</dd>
            </dl>
          </Card>
        </div>
      )}
    </>
  )
}

function OnOff({ v }: { v: boolean }) { return v ? <Pill tone="ok">on</Pill> : <Pill>off</Pill> }
