import { useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { api, Tier, TIERS } from '../lib/api'
import { clearHistory, hasTraffic, Sample, useHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { setPrefs, usePrefs } from '../lib/settings'
import { ms, num, pct, tierVar } from '../lib/format'
import { LineChart, Series } from '../components/Chart'
import { Banner, Card, ErrorNote, Segmented, StalePill, Stat } from '../components/ui'
import { NoTraffic } from './common'

const SERIES = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)', 'var(--series-4)', 'var(--series-5)', 'var(--series-6)']
type Pct = 'p50' | 'p95' | 'p99'

function tierSeries(xs: Sample[], pick: (s: Sample, t: Tier) => number | null): Series[] {
  return TIERS.map(t => ({ key: t, label: t, color: tierVar(t), points: xs.map(s => [s.t, pick(s, t)] as [number, number | null]) }))
}

function meanAcrossBackends(s: Sample, field: 'queue' | 'server'): number | null {
  const active = Object.values(s.backends).filter(b => b.rps > 0)
  if (!active.length) return null
  return active.reduce((sum, b) => sum + b[field], 0) / active.length
}

export function Metrics() {
  const { samples, lastError, last, lastUpdated } = useHistory()
  const hist = usePoll(() => api.metricsHistory(24, 60), [], { intervalMs: 15000 })
  const prefs = usePrefs()
  const [windowMin, setWindowMin] = useState(5)
  const [pctMode, setPctMode] = useState<Pct>('p95')
  const cutoff = Date.now() - windowMin * 60_000
  const xs = samples.filter(s => s.t >= cutoff)
  const traffic = hasTraffic(xs)
  const backends = Array.from(new Set(xs.flatMap(s => Object.keys(s.backends)))).sort()
  const spanS = samples.length > 1 ? (samples[samples.length - 1].t - samples[0].t) / 1000 : 0
  const latestInt = last?.per_tier.interactive
  const totalRpsNow = samples.at(-1)?.totalRps ?? 0
  const buckets = hist.data?.buckets ?? []

  if (lastError && !last) return <ErrorNote error={lastError} />

  return (
    <>
      <div className="page-head">
        <p>Rolling 5-second gateway window sampled every {prefs.intervalMs / 1000} s{spanS ? ` (${Math.round(spanS / 60)} min collected, retaining ${prefs.historyMin} min)` : ''}{hist.data?.history.enabled ? ' · SQLite history active' : ''}.</p>
        <div className="row">
          {lastError && <StalePill updatedMs={lastUpdated} />}
          <Segmented label="Time window" value={windowMin} onChange={setWindowMin} options={[1, 5, 15, 30].filter(m => m <= prefs.historyMin).map(m => ({ value: m, label: `${m} min` }))} />
          <button type="button" className="btn ghost" onClick={clearHistory} title="Start the history again from now"><RotateCcw size={14} />Reset</button>
        </div>
      </div>

      {!prefs.live && <Banner tone="warn">Live updates are paused, so no new points are being added. <button type="button" className="btn sm" style={{ marginLeft: 8 }} onClick={() => setPrefs({ live: true })}>Resume</button></Banner>}

      {!traffic ? <Card><NoTraffic /></Card> : (
        <>
          <div className="grid stats">
            <Stat label="Throughput" value={num(totalRpsNow, 1)} unit="calls/s" foot="live 5 s window" />
            <Stat label={`Interactive ${pctMode}`} value={latestInt?.n ? ms(latestInt[`${pctMode}_ms`]).replace(' ms', '') : '—'} unit={latestInt?.n ? 'ms' : undefined} foot={latestInt?.n ? `mean ${ms(latestInt.mean_ms)}` : 'no interactive calls'} />
            <Stat label="Interactive OK" value={latestInt?.n ? pct(latestInt.ok_frac).replace('%', '') : '—'} unit={latestInt?.n ? '%' : undefined} foot="successful JSON-RPC rate" />
            <Stat label="Backends observed" value={num(backends.length, 0)} foot={backends.length ? backends.join(', ') : 'none in window'} />
          </div>

          <Card title="Latency by tier" sub="End-to-end at the gateway, including queue wait at the gate"
                actions={<Segmented label="Percentile" value={pctMode} onChange={setPctMode} options={[{ value: 'p50', label: 'p50' }, { value: 'p95', label: 'p95' }, { value: 'p99', label: 'p99' }]} />}>
            <LineChart ariaLabel={`${pctMode} latency by tier`} unit="ms" height={236} series={tierSeries(xs, (s, t) => s.tiers[t]?.[pctMode] ?? null)} />
          </Card>
          <div className="grid two">
            <Card title="Throughput by tier" sub="Completed calls per second">
              <LineChart ariaLabel="Throughput by tier" unit="/s" height={195} series={tierSeries(xs, (s, t) => s.tiers[t]?.rps ?? 0)} />
            </Card>
            <Card title="Queue wait vs. server execution" sub="Mean time spent queued at the gate vs. executing on backends">
              <LineChart ariaLabel="Queue wait versus server execution time" unit="ms" height={195} series={[
                { key: 'queue', label: 'Queue wait', color: 'var(--warn)', points: xs.map(s => [s.t, meanAcrossBackends(s, 'queue')]) },
                { key: 'server', label: 'Server execution', color: 'var(--tier-interactive)', points: xs.map(s => [s.t, meanAcrossBackends(s, 'server')]) },
              ]} />
            </Card>
            <Card title="Success rate by tier" sub="Calls without a JSON-RPC error">
              <LineChart ariaLabel="Success rate by tier" unit="%" yMax={100} height={195} fmt={v => v.toFixed(v >= 99.95 ? 0 : 1)}
                         series={tierSeries(xs, (s, t) => (s.tiers[t] ? s.tiers[t]!.ok * 100 : null))} />
            </Card>
            <Card title="Server time by backend" sub="Mean backend execution latency">
              <LineChart ariaLabel="Server time by backend" unit="ms" height={195}
                         series={backends.map((b, i) => ({ key: b, label: b, color: SERIES[i % SERIES.length], points: xs.map(s => [s.t, s.backends[b]?.rps ? s.backends[b].server : null] as [number, number | null]) }))} />
            </Card>
          </div>
          {hist.data?.history.enabled && buckets.length > 0 && (
            <Card title="Persisted historical throughput (last 24 h)" sub={`${hist.data.history.stored_calls} stored calls across restarts (${buckets.length} minute-level buckets)`}>
              <LineChart ariaLabel="Persisted historical throughput" unit="/s" height={180}
                         series={[{ key: 'hist', label: 'Total rate', color: 'var(--series-1)', points: buckets.map(b => [b.ts * 1000, b.rate_rps]) }]} />
            </Card>
          )}
        </>
      )}
    </>
  )
}
