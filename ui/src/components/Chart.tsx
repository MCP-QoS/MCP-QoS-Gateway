import { useEffect, useMemo, useRef, useState } from 'react'
import { clock } from '../lib/format'

export interface Series { key: string; label: string; color: string; points: [number, number | null][] }

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [w, setW] = useState(600)
  useEffect(() => {
    if (!ref.current) return
    const ro = new ResizeObserver(([e]) => setW(Math.max(120, e.contentRect.width)))
    ro.observe(ref.current)
    return () => ro.disconnect()
  }, [])
  return [ref, w] as const
}

function niceMax(v: number): number {
  if (v <= 0) return 1
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  const n = v / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p
}

/** Multi-series time chart. Hover shows a crosshair with every series' value at that time;
 *  clicking a legend tile hides or shows that series. Gaps (null) break the line. */
export function LineChart(props: { series: Series[]; height?: number; fmt?: (v: number) => string; unit?: string; yMax?: number; legend?: boolean; ariaLabel: string }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const [hover, setHover] = useState<number | null>(null)
  const h = props.height ?? 200
  const pad = { l: 46, r: 8, t: 8, b: 22 }
  const visible = props.series.filter(s => !hidden.has(s.key))

  const { t0, t1, ymax, times } = useMemo(() => {
    const all = props.series.flatMap(s => s.points)
    const ts = all.map(p => p[0])
    const vals = visible.flatMap(s => s.points.map(p => p[1]).filter((v): v is number => v !== null))
    const t0 = ts.length ? Math.min(...ts) : Date.now() - 60_000
    const t1 = ts.length ? Math.max(...ts) : Date.now()
    const times = Array.from(new Set(ts)).sort((a, b) => a - b)
    return { t0, t1: t1 === t0 ? t0 + 1000 : t1, ymax: props.yMax ?? niceMax(Math.max(0, ...vals) * 1.1), times }
  }, [props.series, props.yMax, visible])

  const fmt = props.fmt ?? ((v: number) => (ymax >= 10 || Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1)))
  const iw = width - pad.l - pad.r, ih = h - pad.t - pad.b
  const x = (t: number) => pad.l + ((t - t0) / (t1 - t0)) * iw
  const y = (v: number) => pad.t + ih - (Math.min(v, ymax) / ymax) * ih
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => f * ymax)
  const xticks = Math.max(2, Math.min(6, Math.floor(iw / 110)))

  const path = (pts: [number, number | null][]) => {
    let d = '', pen = false
    for (const [t, v] of pts) {
      if (v === null) { pen = false; continue }
      d += `${pen ? 'L' : 'M'}${x(t).toFixed(1)},${y(v).toFixed(1)}`
      pen = true
    }
    return d
  }

  const hoverT = hover === null ? null : times.reduce((best, t) => Math.abs(x(t) - hover) < Math.abs(x(best) - hover) ? t : best, times[0])
  const valueAt = (s: Series, t: number) => s.points.find(p => p[0] === t)?.[1] ?? null
  const latest = (s: Series) => { for (let i = s.points.length - 1; i >= 0; i--) if (s.points[i][1] !== null) return s.points[i][1]; return null }

  return (
    <div className="chart" ref={ref}>
      <svg height={h} role="img" aria-label={props.ariaLabel}
           onMouseMove={e => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); setHover(e.clientX - r.left) }}
           onMouseLeave={() => setHover(null)}>
        {ticks.map(v => (
          <g key={v}>
            <line className="grid-line" x1={pad.l} x2={width - pad.r} y1={y(v)} y2={y(v)} />
            <text className="axis-text" x={pad.l - 6} y={y(v) + 3} textAnchor="end">{fmt(v)}</text>
          </g>
        ))}
        {Array.from({ length: xticks }, (_, i) => t0 + ((t1 - t0) * i) / (xticks - 1)).map((t, i) => (
          <text key={t} className="axis-text" x={x(t)} y={h - 6} textAnchor={i === 0 ? 'start' : i === xticks - 1 ? 'end' : 'middle'}>{clock(t)}</text>
        ))}
        {visible.map(s => (
          <path key={s.key} d={path(s.points)} fill="none" stroke={s.color} strokeWidth={1.75} strokeLinejoin="round" strokeLinecap="round" />
        ))}
        {hoverT !== null && hoverT !== undefined && (
          <g>
            <line className="crosshair" x1={x(hoverT)} x2={x(hoverT)} y1={pad.t} y2={pad.t + ih} />
            {visible.map(s => { const v = valueAt(s, hoverT); return v === null ? null : <circle key={s.key} cx={x(hoverT)} cy={y(v)} r={3} fill={s.color} /> })}
          </g>
        )}
      </svg>
      {hoverT !== null && hoverT !== undefined && (
        <div className="chart-tip" style={{ left: Math.min(Math.max(0, x(hoverT) + 12), width - 170), top: 8 }}>
          <div className="t">{clock(hoverT)}</div>
          {visible.map(s => { const v = valueAt(s, hoverT); return (
            <div className="r" key={s.key}><span className="row" style={{ gap: 6 }}><span className="dot" style={{ color: s.color }} />{s.label}</span><span className="num">{v === null ? '—' : fmt(v)}{props.unit ? ` ${props.unit}` : ''}</span></div>
          ) })}
        </div>
      )}
      {props.legend !== false && (
        <div className="legend">
          {props.series.map(s => { const v = latest(s); return (
            <button key={s.key} type="button" className={`legend-tile ${hidden.has(s.key) ? 'off' : ''}`} style={{ ['--c' as string]: s.color }}
                    aria-pressed={!hidden.has(s.key)} title={hidden.has(s.key) ? 'Show series' : 'Hide series'}
                    onClick={() => setHidden(prev => { const n = new Set(prev); n.has(s.key) ? n.delete(s.key) : n.add(s.key); return n })}>
              <span className="n">{s.label}</span>
              <span className="v">{v === null ? '—' : fmt(v)}{props.unit && <small>{props.unit}</small>}</span>
            </button>
          ) })}
        </div>
      )}
    </div>
  )
}

/** Small area line for stat tiles. */
export function Sparkline({ values, color = 'var(--accent)' }: { values: (number | null)[]; color?: string }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const h = 34
  const vals = values.map(v => v ?? 0)
  if (vals.length < 2) return <div ref={ref} style={{ height: h }} />
  const max = Math.max(...vals) || 1
  const pts = vals.map((v, i) => [(i / (vals.length - 1)) * width, h - 2 - (v / max) * (h - 6)] as const)
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('')
  return (
    <div ref={ref}>
      <svg width="100%" height={h} aria-hidden>
        <path d={`${line}L${width},${h}L0,${h}Z`} fill={color} opacity={0.1} />
        <path d={line} fill="none" stroke={color} strokeWidth={1.5} />
      </svg>
    </div>
  )
}
