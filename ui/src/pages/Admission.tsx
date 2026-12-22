import { useState } from 'react'
import { Cpu, Layers, Pencil } from 'lucide-react'
import { api, GatewayEvent } from '../lib/api'
import { hasTraffic, refreshHistory, useHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { ago, clock, ms, num } from '../lib/format'
import { LineChart } from '../components/Chart'
import { act, Banner, Card, Confirm, Empty, ErrorNote, Gauge, LoadingRows, Modal, Pill, Stat, Toggle } from '../components/ui'
import { NoTraffic } from './common'

const SERIES = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)']

export function Admission() {
  const { samples, last, lastError } = useHistory()
  const events = usePoll(() => api.events(200), [], { intervalMs: 5000 })
  const diag = usePoll(() => api.diagnostics(), [], { intervalMs: 5000 })
  const [editing, setEditing] = useState<{ backend: string; cap: number } | null>(null)
  const [confirmOff, setConfirmOff] = useState(false)
  const traffic = hasTraffic(samples)

  const configEvents = (events.data?.events ?? []).filter(e => e.event === 'config') as (GatewayEvent & { caps?: Record<string, number>; weights?: Record<string, number>; qos_enabled?: boolean })[]
  const capChanges = configEvents.filter(e => e.caps)
  const lastUpdate = diag.data?.controller.last_update_ts ?? null
  const controllerActive = capChanges.length >= 2 && lastUpdate !== null && Date.now() / 1000 - lastUpdate < 30
  const gates = Object.entries(last?.config.gates ?? {})
  const backends = Array.from(new Set([...gates.map(g => g[0]), ...Object.keys(last?.per_backend ?? {})])).sort()
  const qos = last?.config.qos_enabled

  const setQos = async (v: boolean) => {
    await act(() => api.config({ qos_enabled: v }), v ? 'QoS scheduling on' : 'QoS scheduling off: calls are forwarded in arrival order')
    await refreshHistory()
    setConfirmOff(false)
  }

  if (lastError && !last) return <ErrorNote error={lastError} />

  return (
    <>
      <div className="page-head">
        <p>Each backend has a gate that admits at most <i>cap</i> calls at once; the rest wait in a weighted fair queue, so interactive calls overtake batch and background ones. The controller, when running, measures each backend and moves the caps to its capacity knee.</p>
        {last && (
          <label className="row" style={{ gap: 10 }}>
            <span style={{ fontWeight: 500 }}>QoS scheduling</span>
            <Toggle checked={!!qos} label="QoS scheduling" onChange={v => v ? setQos(true) : setConfirmOff(true)} />
          </label>
        )}
      </div>

      {last && !qos && <Banner tone="warn"><b>QoS scheduling is off.</b> Calls go straight to their server in arrival order; caps and tier weights have no effect until you turn it back on.</Banner>}

      <div className="grid stats">
        <Stat label="Gates" icon={<Layers size={13} />} value={num(gates.length, 0)} foot={gates.length ? `${gates.reduce((a, [, g]) => a + g.capacity, 0)} slots in total` : 'created on first call per backend'} />
        <Stat label="Running" value={num(samples.at(-1)?.inFlight ?? 0, 0)} foot="calls inside a gate now" />
        <Stat label="Waiting" value={num(samples.at(-1)?.waiting ?? 0, 0)} tone={(samples.at(-1)?.waiting ?? 0) > 0 ? 'warn' : undefined} foot="calls queued for a slot" />
        <Stat label="Controller" icon={<Cpu size={13} />} value={controllerActive ? 'Active' : capChanges.length ? 'Idle' : 'Not seen'}
              tone={controllerActive ? 'ok' : undefined}
              foot={lastUpdate ? `last config change ${ago(lastUpdate)}` : 'no cap changes since the gateway started'} />
      </div>

      <Card flush title="Backends" sub="Cap = concurrent calls admitted. Server time is what the backend itself took; queue time is the wait at the gate (last 5 s).">
        {!last ? <div className="card-body"><LoadingRows /></div> : backends.length === 0 ? (
          <Empty icon={<Layers size={18} />} title="No backends yet">A gate is created for each backend the first time a call reaches it.</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Backend</th><th style={{ minWidth: 160 }}>Utilisation</th><th className="num">Cap</th><th className="num">Running</th><th className="num">Waiting</th><th className="num">Calls/s</th><th className="num">Server time</th><th className="num">Queue time</th><th /></tr></thead>
              <tbody>{backends.map(b => {
                const g = last.config.gates[b]; const st = last.per_backend[b]
                return (
                  <tr key={b}>
                    <td className="mono" style={{ fontWeight: 500 }}>{b}</td>
                    <td>{g ? <Gauge value={g.in_flight} max={g.capacity} /> : <span className="dim">no gate</span>}</td>
                    <td className="num">{g?.capacity ?? '—'}</td>
                    <td className="num">{g?.in_flight ?? '—'}</td>
                    <td className="num" style={{ color: g?.waiting ? 'var(--warn)' : undefined }}>{g?.waiting ?? '—'}</td>
                    <td className="num">{st ? num(st.rate_rps, 1) : '—'}</td>
                    <td className="num">{st ? ms(st.mean_server_ms) : '—'}</td>
                    <td className="num">{st ? ms(st.mean_queue_ms) : '—'}</td>
                    <td>{g && <button className="btn sm" onClick={() => setEditing({ backend: b, cap: g.capacity })}><Pencil size={13} />Set cap</button>}</td>
                  </tr>
                )
              })}</tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="grid two">
        <Card title="Cap per backend" sub="Since this page opened">
          {!traffic && !capChanges.length ? <NoTraffic compact /> : (
            <LineChart ariaLabel="Cap per backend over time" height={200} fmt={v => v.toFixed(0)}
                       series={backends.map((b, i) => ({ key: b, label: b, color: SERIES[i % SERIES.length], points: samples.map(s => [s.t, s.backends[b]?.cap ?? null] as [number, number | null]) }))} />
          )}
        </Card>
        <Card title="Calls waiting per backend" sub="Since this page opened">
          {!traffic ? <NoTraffic compact /> : (
            <LineChart ariaLabel="Calls waiting per backend" height={200} fmt={v => v.toFixed(0)}
                       series={backends.map((b, i) => ({ key: b, label: b, color: SERIES[i % SERIES.length], points: samples.map(s => [s.t, s.backends[b]?.waiting ?? null] as [number, number | null]) }))} />
          )}
        </Card>
      </div>

      <Card flush title="Configuration changes" sub="Every change to caps, weights or the QoS switch, from the controller, the CLI or this console (newest first)">
        {!events.data ? <div className="card-body"><LoadingRows rows={3} /></div> : configEvents.length === 0 ? (
          <Empty icon={<Cpu size={18} />} title="No changes yet">Start the gateway with its controller (<code>mcp-qos serve</code>) or set a cap above.</Empty>
        ) : (
          <div className="table-wrap" style={{ maxHeight: 320 }}>
            <table className="table">
              <thead><tr><th style={{ width: 110 }}>Time</th><th>Caps</th><th>Weights</th><th>QoS</th></tr></thead>
              <tbody>{configEvents.slice(0, 100).map((e, i) => (
                <tr key={i}>
                  <td className="mono dim">{clock(e.ts * 1000)}</td>
                  <td className="mono">{e.caps ? Object.entries(e.caps).map(([b, n]) => `${b}=${n}`).join('  ') : <span className="dim">—</span>}</td>
                  <td className="mono">{e.weights ? Object.entries(e.weights).map(([t, w]) => `${t}=${w}`).join('  ') : <span className="dim">—</span>}</td>
                  <td>{e.qos_enabled === undefined ? <span className="dim">—</span> : <Pill tone={e.qos_enabled ? 'ok' : 'warn'}>{e.qos_enabled ? 'on' : 'off'}</Pill>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Card>

      {editing && <CapDialog {...editing} controllerActive={controllerActive} onClose={() => setEditing(null)} />}
      {confirmOff && <Confirm title="Turn QoS scheduling off?" danger confirm="Turn off" onClose={() => setConfirmOff(false)} onConfirm={() => setQos(false)}
                              body="Calls will be forwarded in arrival order with no caps and no tier priority. Interactive calls can then queue behind bulk work inside the backend." />}
    </>
  )
}

function CapDialog({ backend, cap, controllerActive, onClose }: { backend: string; cap: number; controllerActive: boolean; onClose: () => void }) {
  const [v, setV] = useState(String(cap))
  const n = Number(v)
  const valid = Number.isInteger(n) && n >= 1 && n <= 10000
  const save = async () => { if (await act(() => api.config({ caps: { [backend]: n } }), `Cap for ${backend} set to ${n}`)) { await refreshHistory(); onClose() } }
  return (
    <Modal title={`Set cap for ${backend}`} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn primary" disabled={!valid || n === cap} onClick={save}>Apply</button>
    </>}>
      <label className="field"><span>Concurrent calls admitted</span>
        <input className="input num" type="number" min={1} max={10000} step={1} autoFocus value={v} onChange={e => setV(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && valid) save() }} />
        <span className="hint">Currently {cap}. Whole number, at least 1.</span>
      </label>
      {controllerActive && <Banner tone="warn">The controller is adjusting caps right now and will replace this value on its next step. To keep a fixed cap, start the gateway with <code>--no-controller --cap {backend}={valid ? n : cap}</code>.</Banner>}
    </Modal>
  )
}
