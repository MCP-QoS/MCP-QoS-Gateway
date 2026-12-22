import { useState } from 'react'
import { CheckCircle2, CircleDashed, Clipboard, Play, XCircle } from 'lucide-react'
import { api } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ago, duration } from '../lib/format'
import { Banner, Card, ErrorNote, LoadingRows, Pill, toast } from '../components/ui'

type Check = { name: string; status: 'pass' | 'warn' | 'fail'; detail: string; ms?: number }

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
    const step = async (name: string, fn: () => Promise<{ status?: 'pass' | 'warn'; detail: string }>) => {
      try {
        const [res, t] = await timed(fn)
        out.push({ name, status: res.status ?? 'pass', detail: res.detail, ms: t })
      } catch (e) {
        out.push({ name, status: 'fail', detail: e instanceof Error ? e.message : String(e) })
      }
      setChecks([...out])
    }
    await step('Gateway health (/healthz)', async () => { const h = await api.health(); return { detail: `status ${h.status}` } })
    await step('Management API (/control/state)', async () => {
      const s = await api.state(5)
      return { status: s.config.qos_enabled ? 'pass' : 'warn', detail: `${Object.keys(s.config.gates).length} gates, QoS ${s.config.qos_enabled ? 'on' : 'off'}` }
    })
    await step('Trust log (/trust/state)', async () => {
      const t = await api.trust(1)
      return { detail: t.trust_enabled ? `mode ${t.mode}` : 'per-call inspection off (connect scans active)' }
    })
    let ups: Awaited<ReturnType<typeof api.upstreams>> | null = null
    await step('Server registry (/control/upstreams)', async () => {
      ups = await api.upstreams()
      return { detail: `${ups.upstreams.length} registered` }
    })
    for (const u of (ups as Awaited<ReturnType<typeof api.upstreams>> | null)?.upstreams ?? []) {
      const st: Check['status'] = u.status === 'ready' ? 'pass' : u.status === 'failed' ? 'fail' : 'warn'
      out.push({
        name: `Server ${u.name}`, status: st,
        detail: `${u.status}${u.detail ? `: ${u.detail}` : ''} · ${u.n_tools} tools · scanned ${ago(u.last_scan_ts ?? u.added_ts)}`,
      })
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
  const bytesLabel = (b?: number) => b === undefined ? '—' : b === 0 ? 'unlimited' : `${(b / (1024 * 1024)).toFixed(b % (1024 * 1024) === 0 ? 0 : 1)} MiB`
  const devFindings: string[] = x ? [
    !x.security.admin_token_set ? 'Management token not set' : '',
    !x.security.mcp_token_set ? '/mcp bearer token not set' : '',
    !x.security.agent_auth_enabled ? 'Agent identity self-reported' : '',
    !x.security.admin_port ? 'Management API shares listener port' : '',
    x.security.upstream_private_allowed ? 'Private upstream URLs allowed' : '',
  ].filter(Boolean) : []

  return (
    <>
      <div className="page-head">
        <p>Runtime environment, security posture and live connectivity checks from this browser. Secrets are reported only as set or unset.</p>
        <div className="row">
          <button type="button" className="btn" onClick={copy} disabled={!x}><Clipboard size={14} />Copy report</button>
          <button type="button" className="btn primary" onClick={run} disabled={running}><Play size={14} />{running ? 'Running…' : 'Run checks'}</button>
        </div>
      </div>

      {d.error && <ErrorNote error={d.error} onRetry={d.refresh} />}

      {devFindings.length > 0 && (
        <Banner tone="warn">
          <span><b>Local / development security posture active:</b> {devFindings.join(' · ')}. Enable <code>MCPQOS_ADMIN_TOKEN</code>, <code>MCPQOS_MCP_TOKEN</code>, verified agent tokens, and a split <code>MCPQOS_ADMIN_PORT</code> before network exposure.</span>
        </Banner>
      )}

      {checks && (
        <Card flush title="Checks" sub="Run from this browser through the same API the console uses">
          <div className="table-wrap"><table className="table">
            <thead><tr><th style={{ width: 92 }}>State</th><th>Check</th><th>Result</th><th className="num">Time</th></tr></thead>
            <tbody>{checks.map(c => (
              <tr key={c.name}>
                <td>{c.status === 'pass' ? <Pill tone="ok"><CheckCircle2 size={12} />Pass</Pill>
                  : c.status === 'fail' ? <Pill tone="err"><XCircle size={12} />Fail</Pill>
                  : <Pill tone="warn"><CircleDashed size={12} />Warn</Pill>}</td>
                <td style={{ fontWeight: 500 }}>{c.name}</td><td className="muted">{c.detail}</td><td className="num dim">{c.ms !== undefined ? `${c.ms.toFixed(0)} ms` : ''}</td>
              </tr>
            ))}</tbody>
          </table></div>
        </Card>
      )}

      {!x ? (!d.error && <Card><LoadingRows rows={6} /></Card>) : (
        <div className="grid two">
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
              <dt>MCP versions</dt><dd className="mono">{[...x.protocol_versions.modern, ...x.protocol_versions.legacy].join(', ')}</dd>
            </dl>
          </Card>
          <Card title="Security posture">
            <dl className="kv">
              <dt>Management token</dt><dd>{x.security.admin_token_set ? <Pill tone="ok">set</Pill> : <Pill>not set</Pill>}</dd>
              <dt>Local admin</dt><dd>{x.security.admin_loopback_allowed ? 'allowed on loopback' : 'token required'}</dd>
              <dt>Split admin port</dt><dd className="mono">{x.security.admin_port ? `127.0.0.1:${x.security.admin_port}` : 'shared listener'}</dd>
              <dt>/mcp bearer token</dt><dd>{x.security.mcp_token_set ? <Pill tone="ok">set</Pill> : <Pill>not set</Pill>}</dd>
              <dt>Agent identity auth</dt><dd>{x.security.agent_auth_enabled ? <Pill tone="ok">token verified</Pill> : 'self-reported'}</dd>
              <dt>stdio allowlist</dt><dd>{x.security.stdio_allowlist.length ? <span className="mono">{x.security.stdio_allowlist.join(', ')}</span> : <span className="muted">empty (refused)</span>}</dd>
              <dt>Private upstreams</dt><dd>{x.security.upstream_private_allowed ? <Pill tone="warn">allowed</Pill> : 'refused'}</dd>
              <dt>DNS re-check</dt><dd>{x.security.upstream_dns_recheck === false ? <Pill tone="warn">off</Pill> : <Pill tone="ok">on</Pill>}</dd>
              <dt>Max reply size</dt><dd className="mono">{bytesLabel(x.security.max_response_bytes)}</dd>
              <dt>Extra origins</dt><dd>{x.security.extra_origins}</dd>
            </dl>
          </Card>
          <Card title="In-memory buffers & persistence">
            <dl className="kv">
              <dt>Agents seen</dt><dd className="num">{x.counts.sessions}</dd>
              <dt>Verified agents</dt><dd className="num">{x.counts.registered_agents ?? 0}</dd>
              <dt>Policies / overrides</dt><dd className="num">{x.counts.upstream_policies ?? 0} / {x.counts.tool_overrides ?? 0}</dd>
              <dt>Calls recorded</dt><dd className="num">{x.counts.calls_recorded} <span className="dim">(in-memory buffer)</span></dd>
              <dt>Telemetry rows</dt><dd className="num">{x.counts.window_rows}</dd>
              <dt>OTLP span export</dt><dd>{x.observability?.otel.enabled ? <Pill tone="ok">{x.observability.otel.exported} sent</Pill> : <span className="muted">off</span>}</dd>
              <dt>SQLite retention</dt><dd>{x.observability?.history.enabled ? <Pill tone="ok">{x.observability.history.stored_calls} stored</Pill> : <span className="muted">in-memory default</span>}</dd>
            </dl>
          </Card>
          {x.capabilities_matrix && (
            <Card title="MCP capability support">
              <dl className="kv">
                <dt>tools/list</dt><dd><Pill tone="ok">multi-upstream aggregated</Pill></dd>
                <dt>tools/call</dt><dd><Pill tone="ok">QoS scheduled + trust gated</Pill></dd>
                <dt>tasks/*</dt><dd><Pill tone="ok">SEP-2663 gateway tasks</Pill></dd>
                <dt>resources / prompts</dt><dd><Pill tone="outline">deferred to P2</Pill></dd>
              </dl>
            </Card>
          )}
        </div>
      )}
    </>
  )
}

function OnOff({ v }: { v: boolean }) { return v ? <Pill tone="ok">on</Pill> : <Pill>off</Pill> }
