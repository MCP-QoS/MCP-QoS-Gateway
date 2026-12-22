import { useEffect, useState } from 'react'
import { KeyRound, Monitor, Moon, Save, Sun } from 'lucide-react'
import { adminToken, api, TIERS } from '../lib/api'
import { refreshHistory, useHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { setPrefs, usePrefs } from '../lib/settings'
import { act, Banner, BrandLogo, Card, Confirm, Pill, Segmented, TierLabel, Toggle } from '../components/ui'

export function Settings() {
  const prefs = usePrefs()
  const { last } = useHistory()
  return (
    <>
      <div className="grid two">
        <Card title="Appearance" sub="Persisted in browser localStorage">
          <div className="stack" style={{ gap: 16 }}>
            <Row label="Theme" hint="True-black dark mode, clean light mode, or follow your OS preference.">
              <Segmented label="Theme" value={prefs.theme} onChange={v => setPrefs({ theme: v })} options={[
                { value: 'light', label: <><Sun size={13} />Light</> }, { value: 'dark', label: <><Moon size={13} />Dark</> }, { value: 'system', label: <><Monitor size={13} />System</> }]} />
            </Row>
          </div>
        </Card>
        <Card title="Live data" sub="Persisted in browser localStorage">
          <div className="stack" style={{ gap: 16 }}>
            <Row label="Live updates" hint="Pausing stops polling in this tab; gateway traffic is unaffected.">
              <Toggle checked={prefs.live} label="Live updates" onChange={v => setPrefs({ live: v })} />
            </Row>
            <Row label="Refresh every">
              <Segmented label="Refresh interval" value={prefs.intervalMs} onChange={v => setPrefs({ intervalMs: v })} options={[1000, 2000, 5000, 10000].map(v => ({ value: v, label: `${v / 1000} s` }))} />
            </Row>
            <Row label="Chart history" hint="How long browser-collected samples stay in memory.">
              <Segmented label="Chart history" value={prefs.historyMin} onChange={v => setPrefs({ historyMin: v })} options={[15, 30, 60].map(v => ({ value: v, label: `${v} min` }))} />
            </Row>
          </div>
        </Card>
      </div>

      <WeightsCard weights={last?.config.weights} qos={last?.config.qos_enabled} />
      <ObservabilityCard />
      <TokenCard />
    </>
  )
}

function Row(props: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="row between" style={{ alignItems: 'flex-start', gap: 16 }}>
      <div><div style={{ fontWeight: 500 }}>{props.label}</div>{props.hint && <div className="muted" style={{ fontSize: 12, maxWidth: 340 }}>{props.hint}</div>}</div>
      {props.children}
    </div>
  )
}

function WeightsCard({ weights, qos }: { weights?: Record<string, number>; qos?: boolean }) {
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [confirmOff, setConfirmOff] = useState(false)
  useEffect(() => { if (weights && !Object.keys(draft).length) setDraft(Object.fromEntries(TIERS.map(t => [t, String(weights[t] ?? '')]))) }, [weights, draft])
  const parsed = Object.fromEntries(TIERS.map(t => [t, Number(draft[t])]))
  const valid = TIERS.every(t => Number.isFinite(parsed[t]) && parsed[t] > 0 && parsed[t] <= 1000)
  const dirty = !!weights && TIERS.some(t => parsed[t] !== weights[t])
  const total = TIERS.reduce((a, t) => a + (parsed[t] > 0 ? parsed[t] : 0), 0)
  const save = async () => { if (await act(() => api.config({ weights: parsed }), 'Tier weights updated')) { await refreshHistory(); setDraft({}) } }
  const setQos = async (v: boolean) => { await act(() => api.config({ qos_enabled: v }), v ? 'QoS scheduling on' : 'QoS scheduling off'); await refreshHistory(); setConfirmOff(false) }

  return (
    <Card title="Scheduling" sub="Applies immediately to the running gateway. Restarting returns to start-up defaults.">
      {!weights ? <p className="muted" style={{ margin: 0 }}>Waiting for the gateway…</p> : (
        <div className="stack" style={{ gap: 18 }}>
          <Row label="QoS scheduling" hint="Off forwards every call in arrival order, with no caps and no tier priority.">
            <span className="row">{qos ? <Pill tone="ok">on</Pill> : <Pill tone="warn">off</Pill>}<Toggle checked={!!qos} label="QoS scheduling" onChange={v => v ? setQos(true) : setConfirmOff(true)} /></span>
          </Row>
          <div>
            <div style={{ fontWeight: 500 }}>Tier weights</div>
            <div className="muted" style={{ fontSize: 12, marginBottom: 10 }}>When calls compete for a gate, each tier receives slots proportional to its weight.</div>
            <div className="grid three">
              {TIERS.map(t => (
                <label key={t} className="field"><span><TierLabel tier={t} /></span>
                  <input id={`weight-${t}`} name={`weight_${t}`} className="input num" type="number" min={0.01} step="any" value={draft[t] ?? ''} onChange={e => setDraft({ ...draft, [t]: e.target.value })} aria-label={`${t} weight`} />
                  <span className="hint num">{valid && total ? `${((parsed[t] / total) * 100).toFixed(0)}% of slots under contention` : 'must be a number above 0'}</span>
                </label>
              ))}
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              <button type="button" className="btn primary" disabled={!valid || !dirty} onClick={save}>Apply weights</button>
              <button type="button" className="btn ghost" disabled={!dirty} onClick={() => setDraft({})}>Discard</button>
            </div>
          </div>
        </div>
      )}
      {confirmOff && <Confirm title="Turn QoS scheduling off?" danger confirm="Turn off" onClose={() => setConfirmOff(false)} onConfirm={() => setQos(false)}
                              body="Calls will be forwarded in arrival order with no caps and no tier priority." />}
    </Card>
  )
}

function ObservabilityCard() {
  const obs = usePoll(() => api.observability(), [], { intervalMs: 10000 })
  const [otlpEndpoint, setOtlpEndpoint] = useState('')
  const [serviceName, setServiceName] = useState('mcp-qos-gateway')
  const [persistEnabled, setPersistEnabled] = useState(false)
  const [retentionHours, setRetentionHours] = useState(168)
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    if (obs.data && !loaded) {
      setOtlpEndpoint(obs.data.otel.endpoint ?? '')
      setServiceName(obs.data.otel.service_name || 'mcp-qos-gateway')
      setPersistEnabled(obs.data.history.enabled)
      setRetentionHours(obs.data.history.retention_hours || 168)
      setLoaded(true)
    }
  }, [obs.data, loaded])

  const save = async () => {
    if (await act(() => api.updateObservability({
      otel: { endpoint: otlpEndpoint.trim(), service_name: serviceName.trim() || 'mcp-qos-gateway' },
      history: { enabled: persistEnabled, retention_hours: Number(retentionHours) || 168 },
    }), 'Observability and retention settings saved')) {
      obs.refresh()
    }
  }

  return (
    <Card title="Observability & trace retention" sub="Optional OpenTelemetry (OTLP/HTTP JSON) span export for Langfuse correlation and local SQLite persistence."
          actions={<button type="button" className="btn sm primary" onClick={save}><Save size={12} />Save</button>}>
      <div className="stack">
        <div className="grid two">
          <label className="field" htmlFor="obs-otlp-endpoint"><span>OTLP collector base URL <span className="dim">(optional)</span></span>
            <input id="obs-otlp-endpoint" name="otlpEndpoint" className="input mono" placeholder="https://cloud.langfuse.com/api/public/otel" value={otlpEndpoint} onChange={e => setOtlpEndpoint(e.target.value)} />
            <span className="hint">Posts JSON spans to <code>{'{endpoint}'}/v1/traces</code>. Leave blank to disable.</span>
          </label>
          <label className="field" htmlFor="obs-service-name"><span>OTel service name</span>
            <input id="obs-service-name" name="otlpServiceName" className="input mono" value={serviceName} onChange={e => setServiceName(e.target.value)} />
          </label>
        </div>
        <div className="grid two">
          <Row label="Persistent local SQLite history" hint="Opt-in storage in ~/.mcpqos/history.db so traces survive restarts.">
            <Toggle checked={persistEnabled} label="Persistent local SQLite history" onChange={setPersistEnabled} />
          </Row>
          <label className="field" htmlFor="obs-retention-hours"><span>Retention window (hours)</span>
            <input id="obs-retention-hours" name="retentionHours" className="input num" type="number" min={1} value={retentionHours} onChange={e => setRetentionHours(Number(e.target.value))} />
          </label>
        </div>
        {obs.data && (
          <div className="row dim" style={{ gap: 16 }}>
            <span>OTel: {obs.data.otel.enabled ? `${obs.data.otel.exported} exported · ${obs.data.otel.queued} queued` : 'off'}</span>
            <span>SQLite: {obs.data.history.enabled ? `${obs.data.history.stored_calls} stored calls` : 'in-memory only (default)'}</span>
          </div>
        )}
      </div>
    </Card>
  )
}

function TokenCard() {
  const [has, setHas] = useState(!!adminToken.get())
  const [v, setV] = useState('')
  return (
    <Card title={<span className="row"><BrandLogo size={18} />Management access</span>} sub="Required only when accessing the console from a remote host or with MCPQOS_ADMIN_LOOPBACK=0">
      <div className="stack" style={{ gap: 12 }}>
        <p className="muted" style={{ margin: 0 }}>On the gateway's own loopback interface, the console works without a token by default. From other hosts, provide the token configured in <code>MCPQOS_ADMIN_TOKEN</code>. Stored in <code>sessionStorage</code> for this tab only.</p>
        {has ? (
          <div className="row"><Pill tone="ok"><KeyRound size={12} />Token set for this tab</Pill>
            <button type="button" className="btn sm" onClick={() => { adminToken.set(''); setHas(false) }}>Forget token</button></div>
        ) : (
          <form className="row" onSubmit={e => { e.preventDefault(); if (v.trim()) { adminToken.set(v.trim()); setV(''); setHas(true) } }}>
            <input id="admin-token-input" name="adminToken" className="input mono" type="password" autoComplete="off" placeholder="Management token" value={v} onChange={e => setV(e.target.value)} style={{ width: 320, maxWidth: '100%' }} aria-label="Management token" />
            <button type="submit" className="btn primary" disabled={!v.trim()}>Use token</button>
          </form>
        )}
        <Banner tone="info">Start-up flags and security configuration (ports, upstreams, trust mode, allowlists) are shown on <b>Diagnostics</b> and changed via <code>mcp-qos serve</code> or environment variables.</Banner>
      </div>
    </Card>
  )
}
