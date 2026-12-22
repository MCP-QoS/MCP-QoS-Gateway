import { useEffect, useState } from 'react'
import { AlertTriangle, Bell, Check, CheckCircle2, Save, ShieldAlert } from 'lucide-react'
import { computeSystemHealth, refreshAlerts, useAlerts } from '../lib/alertsStore'
import { AlertRule, api } from '../lib/api'
import { ago, ms, num } from '../lib/format'
import { act, Card, Empty, ErrorNote, LoadingRows, Pill, Stat } from '../components/ui'

export function Alerts() {
  const data = useAlerts()
  const [draft, setDraft] = useState<AlertRule | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (data.data?.rules && draft === null) setDraft(data.data.rules)
  }, [data.data, draft])

  const snap = data.data
  const slo = snap?.slo
  const sysHealth = computeSystemHealth(snap)

  const saveRules = async () => {
    if (!draft) return
    setBusy(true)
    if (await act(() => api.updateAlertRules(draft), 'SLO & alert rules saved')) {
      setDraft(null)
      await refreshAlerts()
    }
    setBusy(false)
  }

  const ack = async (id: string) => {
    if (await act(() => api.ackAlert(id), 'Alert acknowledged')) await refreshAlerts()
  }

  return (
    <>
      <div className="page-head">
        <p>Service-level objectives, backend saturation thresholds, upstream disconnect alerts, and tool-definition drift incidents.</p>
      </div>

      <div className="grid stats">
        <Stat label="System & SLO" icon={<CheckCircle2 size={13} />}
              value={sysHealth.label}
              tone={sysHealth.tone}
              foot={sysHealth.detail} />
        <Stat label="Firing alerts" icon={<AlertTriangle size={13} />}
              value={snap ? num(snap.firing_count, 0) : '—'}
              tone={snap && snap.firing_count > 0 ? 'err' : undefined}
              foot={snap ? `${snap.acknowledged_count} acknowledged` : '—'} />
        <Stat label="Interactive p95" value={slo && slo.samples ? ms(slo.interactive_p95_ms) : '—'}
              foot={slo ? `target ≤ ${ms(slo.targets.interactive_p95_ms)}` : '—'} />
        <Stat label="Error rate" icon={<ShieldAlert size={13} />} value={slo && slo.samples ? `${slo.error_rate_pct.toFixed(1)}%` : '—'}
              foot={slo ? `target ≤ ${slo.targets.error_rate_pct.toFixed(1)}%` : '—'} />
      </div>

      <Card flush title="Active & acknowledged incidents" sub="Resolved incidents move to history automatically when metrics recover.">
        {data.error ? <div className="card-body"><ErrorNote error={data.error} onRetry={refreshAlerts} /></div>
          : !snap ? <div className="card-body"><LoadingRows rows={3} /></div>
          : snap.active.length === 0 ? (
            <Empty icon={<Bell size={18} />} title="No active alerts">All SLO thresholds, backend gates, and upstream checks are currently within target.</Empty>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>State</th><th>Severity</th><th>Incident</th><th>Detail</th><th>Last seen</th><th /></tr></thead>
                <tbody>{snap.active.map(a => (
                  <tr key={a.id}>
                    <td><Pill tone={a.status === 'firing' ? 'err' : 'warn'} dot>{a.status}</Pill></td>
                    <td><Pill tone={a.severity === 'critical' ? 'err' : 'warn'}>{a.severity}</Pill></td>
                    <td style={{ fontWeight: 500 }}>{a.title}</td>
                    <td className="mono dim">{a.detail}</td>
                    <td className="dim">{ago(a.last_ts)}</td>
                    <td>{a.status === 'firing' && (
                      <button type="button" className="btn sm" onClick={() => ack(a.id)}><Check size={12} />Acknowledge</button>
                    )}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
      </Card>

      <div className="grid two">
        <Card title="SLO targets & alert thresholds" sub="Stored in ~/.mcpqos/alerts.json (0 disables a numeric threshold)."
              actions={draft && <button type="button" className="btn primary sm" disabled={busy} onClick={saveRules}><Save size={12} />Save rules</button>}>
          {!draft ? <LoadingRows rows={5} /> : (
            <div className="stack">
              <div className="grid two">
                <label className="field" htmlFor="rule-p95"><span>Interactive p95 target (ms)</span>
                  <input id="rule-p95" name="interactive_p95_ms" className="input num" type="number" min={0} value={draft.interactive_p95_ms} onChange={e => setDraft({ ...draft, interactive_p95_ms: Number(e.target.value) })} /></label>
                <label className="field" htmlFor="rule-p99"><span>Interactive p99 target (ms)</span>
                  <input id="rule-p99" name="interactive_p99_ms" className="input num" type="number" min={0} value={draft.interactive_p99_ms} onChange={e => setDraft({ ...draft, interactive_p99_ms: Number(e.target.value) })} /></label>
                <label className="field" htmlFor="rule-qwait"><span>Max queue wait (ms)</span>
                  <input id="rule-qwait" name="max_queue_wait_ms" className="input num" type="number" min={0} value={draft.max_queue_wait_ms} onChange={e => setDraft({ ...draft, max_queue_wait_ms: Number(e.target.value) })} /></label>
                <label className="field" htmlFor="rule-util"><span>Backend utilization (%)</span>
                  <input id="rule-util" name="backend_utilization_pct" className="input num" type="number" min={0} max={100} value={draft.backend_utilization_pct} onChange={e => setDraft({ ...draft, backend_utilization_pct: Number(e.target.value) })} /></label>
                <label className="field" htmlFor="rule-err"><span>Error rate threshold (%)</span>
                  <input id="rule-err" name="error_rate_pct" className="input num" type="number" min={0} max={100} value={draft.error_rate_pct} onChange={e => setDraft({ ...draft, error_rate_pct: Number(e.target.value) })} /></label>
                <label className="field" htmlFor="rule-win"><span>Evaluation window (s)</span>
                  <input id="rule-win" name="window_s" className="input num" type="number" min={5} value={draft.window_s} onChange={e => setDraft({ ...draft, window_s: Number(e.target.value) })} /></label>
              </div>
              <div className="row" style={{ gap: 20 }}>
                <label className="check" htmlFor="rule-disconnect">
                  <input id="rule-disconnect" name="upstream_disconnect" type="checkbox" checked={draft.upstream_disconnect} onChange={e => setDraft({ ...draft, upstream_disconnect: e.target.checked })} />
                  <span>Alert on upstream disconnect</span>
                </label>
                <label className="check" htmlFor="rule-drift">
                  <input id="rule-drift" name="tool_drift" type="checkbox" checked={draft.tool_drift} onChange={e => setDraft({ ...draft, tool_drift: e.target.checked })} />
                  <span>Alert on tool-definition drift</span>
                </label>
              </div>
              <label className="field" htmlFor="rule-webhook"><span>Webhook URL <span className="dim">(optional JSON POST on new firing incident)</span></span>
                <input id="rule-webhook" name="webhook_url" className="input mono" placeholder="https://hooks.example.com/mcp-qos" value={draft.webhook_url} onChange={e => setDraft({ ...draft, webhook_url: e.target.value })} />
                <span className="hint">Validated by the gateway SSRF policy unless private upstreams are allowed.</span>
              </label>
            </div>
          )}
        </Card>

        <Card flush title="Incident history" sub="Recently resolved SLO and health incidents">
          {!snap ? <div className="card-body"><LoadingRows rows={4} /></div> : snap.history.length === 0 ? (
            <Empty icon={<CheckCircle2 size={18} />} title="No past incidents recorded" />
          ) : (
            <div className="table-wrap" style={{ maxHeight: 380 }}>
              <table className="table">
                <thead><tr><th>Incident</th><th>Severity</th><th>Resolved</th></tr></thead>
                <tbody>{snap.history.slice(0, 50).map(h => (
                  <tr key={h.id}>
                    <td><div style={{ fontWeight: 500 }}>{h.title}</div><div className="dim mono">{h.detail}</div></td>
                    <td><Pill tone={h.severity === 'critical' ? 'err' : 'warn'}>{h.severity}</Pill></td>
                    <td className="dim">{ago(h.resolved_ts ?? h.last_ts)}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </>
  )
}
