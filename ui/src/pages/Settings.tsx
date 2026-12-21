import { useEffect, useState } from 'react'
import { KeyRound, Monitor, Moon, Sun } from 'lucide-react'
import { adminToken, api, TIERS } from '../lib/api'
import { refreshHistory, useHistory } from '../lib/history'
import { setPrefs, usePrefs } from '../lib/settings'
import { act, Banner, Card, Confirm, Pill, Segmented, TierLabel, Toggle } from '../components/ui'

export function Settings() {
  const prefs = usePrefs()
  const { last } = useHistory()
  return (
    <>
      <div className="grid two">
        <Card title="Appearance" sub="Saved in this browser">
          <div className="stack" style={{ gap: 16 }}>
            <Row label="Theme" hint="System follows your operating system's light or dark setting.">
              <Segmented label="Theme" value={prefs.theme} onChange={v => setPrefs({ theme: v })} options={[
                { value: 'light', label: <><Sun size={13} />Light</> }, { value: 'dark', label: <><Moon size={13} />Dark</> }, { value: 'system', label: <><Monitor size={13} />System</> }]} />
            </Row>
          </div>
        </Card>
        <Card title="Live data" sub="Saved in this browser">
          <div className="stack" style={{ gap: 16 }}>
            <Row label="Live updates" hint="Pausing stops all polling; the gateway is unaffected.">
              <Toggle checked={prefs.live} label="Live updates" onChange={v => setPrefs({ live: v })} />
            </Row>
            <Row label="Refresh every">
              <Segmented label="Refresh interval" value={prefs.intervalMs} onChange={v => setPrefs({ intervalMs: v })} options={[1000, 2000, 5000, 10000].map(v => ({ value: v, label: `${v / 1000} s` }))} />
            </Row>
            <Row label="Chart history" hint="How much of the history kept in this tab the charts can show.">
              <Segmented label="Chart history" value={prefs.historyMin} onChange={v => setPrefs({ historyMin: v })} options={[15, 30, 60].map(v => ({ value: v, label: `${v} min` }))} />
            </Row>
          </div>
        </Card>
      </div>

      <WeightsCard weights={last?.config.weights} qos={last?.config.qos_enabled} />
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
    <Card title="Scheduling" sub="Applies to the running gateway immediately. Not saved: a gateway restart returns to its start-up settings.">
      {!weights ? <p className="muted" style={{ margin: 0 }}>Waiting for the gateway…</p> : (
        <div className="stack" style={{ gap: 18 }}>
          <Row label="QoS scheduling" hint="Off forwards every call in arrival order, with no caps and no tier priority.">
            <span className="row">{qos ? <Pill tone="ok">on</Pill> : <Pill tone="warn">off</Pill>}<Toggle checked={!!qos} label="QoS scheduling" onChange={v => v ? setQos(true) : setConfirmOff(true)} /></span>
          </Row>
          <div>
            <div style={{ fontWeight: 500 }}>Tier weights</div>
            <div className="muted" style={{ fontSize: 12, marginBottom: 10 }}>When calls compete for a gate, each tier gets slots in proportion to its weight. The controller may also change these.</div>
            <div className="grid three">
              {TIERS.map(t => (
                <label key={t} className="field"><span><TierLabel tier={t} /></span>
                  <input className="input num" type="number" min={0.01} step="any" value={draft[t] ?? ''} onChange={e => setDraft({ ...draft, [t]: e.target.value })} aria-label={`${t} weight`} />
                  <span className="hint num">{valid && total ? `${((parsed[t] / total) * 100).toFixed(0)}% of slots under contention` : 'must be a number above 0'}</span>
                </label>
              ))}
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn primary" disabled={!valid || !dirty} onClick={save}>Apply weights</button>
              <button className="btn ghost" disabled={!dirty} onClick={() => setDraft({})}>Discard</button>
            </div>
          </div>
        </div>
      )}
      {confirmOff && <Confirm title="Turn QoS scheduling off?" danger confirm="Turn off" onClose={() => setConfirmOff(false)} onConfirm={() => setQos(false)}
                              body="Calls will be forwarded in arrival order with no caps and no tier priority." />}
    </Card>
  )
}

function TokenCard() {
  const [has, setHas] = useState(!!adminToken.get())
  const [v, setV] = useState('')
  return (
    <Card title="Management access" sub="Needed only when this console is opened from another machine">
      <div className="stack" style={{ gap: 12 }}>
        <p className="muted" style={{ margin: 0 }}>On the gateway's own machine the console works without a token. From anywhere else the gateway requires the token it was started with (<code>MCPQOS_ADMIN_TOKEN</code>). The token is kept for this tab only and sent as a bearer header; it is never written to disk.</p>
        {has ? (
          <div className="row"><Pill tone="ok"><KeyRound size={12} />Token set for this tab</Pill>
            <button className="btn sm" onClick={() => { adminToken.set(''); setHas(false) }}>Forget token</button></div>
        ) : (
          <form className="row" onSubmit={e => { e.preventDefault(); if (v.trim()) { adminToken.set(v.trim()); setV(''); setHas(true) } }}>
            <input className="input mono" type="password" autoComplete="off" placeholder="Management token" value={v} onChange={e => setV(e.target.value)} style={{ width: 320, maxWidth: '100%' }} aria-label="Management token" />
            <button className="btn primary" disabled={!v.trim()}>Use token</button>
          </form>
        )}
        <Banner tone="info">Settings the gateway reads at start-up (ports, upstreams, trust mode, allowlists) are shown on <b>Diagnostics</b> and changed with <code>mcp-qos serve</code> flags or environment variables.</Banner>
      </div>
    </Card>
  )
}
