import { useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { Tier, TIERS } from '../lib/api'
import { clearHistory, hasTraffic, Sample, useHistory } from '../lib/history'
import { setPrefs, usePrefs } from '../lib/settings'
import { tierVar } from '../lib/format'
import { LineChart, Series } from '../components/Chart'
import { Banner, Card, ErrorNote, Segmented } from '../components/ui'
import { NoTraffic } from './common'

const SERIES = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)']
type Pct = 'p50' | 'p95' | 'p99'

function tierSeries(xs: Sample[], pick: (s: Sample, t: Tier) => number | null): Series[] {
  return TIERS.map(t => ({ key: t, label: t, color: tierVar(t), points: xs.map(s => [s.t, pick(s, t)] as [number, number | null]) }))
}

export function Metrics() {
  const { samples, lastError, last } = useHistory()
  const prefs = usePrefs()
  const [windowMin, setWindowMin] = useState(5)
  const [pct, setPct] = useState<Pct>('p95')
  const cutoff = Date.now() - windowMin * 60_000
  const xs = samples.filter(s => s.t >= cutoff)
  const traffic = hasTraffic(xs)
  const backends = Array.from(new Set(xs.flatMap(s => Object.keys(s.backends)))).sort()
  const spanS = samples.length > 1 ? (samples[samples.length - 1].t - samples[0].t) / 1000 : 0

  if (lastError && !last) return <ErrorNote error={lastError} />

  return (
    <>
      <div className="page-head">
        <p>Each point is one reading of the gateway's last-5-second window, taken every {prefs.intervalMs / 1000} s while this console is open. Nothing is stored on the gateway, so history starts when you open the console{spanS ? ` (now ${Math.round(spanS / 60)} min)` : ''} and keeps the last {prefs.historyMin} min.</p>
        <div className="row">
          <Segmented label="Time window" value={windowMin} onChange={setWindowMin} options={[1, 5, 15, 30].filter(m => m <= prefs.historyMin).map(m => ({ value: m, label: `${m} min` }))} />
          <button className="btn ghost" onClick={clearHistory} title="Start the history again from now"><RotateCcw size={14} />Reset</button>
        </div>
      </div>

      {!prefs.live && <Banner tone="warn">Live updates are paused, so no new points are being added. <button className="btn sm" style={{ marginLeft: 8 }} onClick={() => setPrefs({ live: true })}>Resume</button></Banner>}

      {!traffic ? <Card><NoTraffic /></Card> : (
        <>
          <Card title="Latency by tier" sub="End-to-end at the gateway, including time waiting at the gate"
                actions={<Segmented label="Percentile" value={pct} onChange={setPct} options={[{ value: 'p50', label: 'p50' }, { value: 'p95', label: 'p95' }, { value: 'p99', label: 'p99' }]} />}>
            <LineChart ariaLabel={`${pct} latency by tier`} unit="ms" height={260} series={tierSeries(xs, (s, t) => s.tiers[t]?.[pct] ?? null)} />
          </Card>
          <div className="grid two">
            <Card title="Throughput by tier" sub="Completed calls per second">
              <LineChart ariaLabel="Throughput by tier" unit="/s" height={200} series={tierSeries(xs, (s, t) => s.tiers[t]?.rps ?? 0)} />
            </Card>
            <Card title="Queue time by tier" sub="Mean wait at the gate before the call is sent">
              <LineChart ariaLabel="Queue time by tier" unit="ms" height={200} series={tierSeries(xs, (s, t) => s.tiers[t]?.queue ?? null)} />
            </Card>
            <Card title="Success rate by tier" sub="Calls without a JSON-RPC error">
              <LineChart ariaLabel="Success rate by tier" unit="%" height={200} yMax={100} fmt={v => v.toFixed(v >= 99.95 ? 0 : 1)}
                         series={tierSeries(xs, (s, t) => (s.tiers[t] ? s.tiers[t]!.ok * 100 : null))} />
            </Card>
            <Card title="Server time by backend" sub="What the backend itself reported taking (mean)">
              <LineChart ariaLabel="Server time by backend" unit="ms" height={200}
                         series={backends.map((b, i) => ({ key: b, label: b, color: SERIES[i % SERIES.length], points: xs.map(s => [s.t, s.backends[b]?.rps ? s.backends[b].server : null] as [number, number | null]) }))} />
            </Card>
          </div>
        </>
      )}
    </>
  )
}
