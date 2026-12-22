import React, { useEffect, useState } from 'react'
import { api, type FigureInfo } from '../../services/api'
import type { ResultSummary } from '../../types'
import { RefreshCw, FileText, ImageIcon, Database } from 'lucide-react'

// Human titles for the generated figures (analysis/figures.py names).
const FIG_TITLE: Record<string, string> = {
  f1_degradation: 'Latency cliff under concurrency (E1)',
  f2_latency_cdf: 'Interactive latency CDF — baseline vs QoS (E4)',
  f6_qpc_vs_static: 'QPC vs static placement — headline (E7 / G4)',
  f7_shift_timeline: 'Adaptation under capacity shift (E9 / G6)',
  f8_sim_scale: 'Digital-twin scale sweep (E8)',
  f9_utilization: 'Backend utilization vs load',
}

// ── Minimal Markdown renderer (headers, tables, bold/italic/code) ───────────────
function inline(s: string): React.ReactNode[] {
  const parts: React.ReactNode[] = []
  const re = /(\*\*[^*]+\*\*|_[^_]+_|`[^`]+`|\$[^$]+\$)/g
  let last = 0, m: RegExpExecArray | null, i = 0
  while ((m = re.exec(s))) {
    if (m.index > last) parts.push(s.slice(last, m.index))
    const tok = m[0]
    if (tok.startsWith('**')) parts.push(<strong key={i++} style={{ color: 'var(--text)' }}>{tok.slice(2, -2)}</strong>)
    else if (tok.startsWith('_')) parts.push(<em key={i++}>{tok.slice(1, -1)}</em>)
    else if (tok.startsWith('`')) parts.push(<code key={i++} className="font-mono text-[0.92em]">{tok.slice(1, -1)}</code>)
    else parts.push(<em key={i++} className="font-mono opacity-80">{tok.slice(1, -1)}</em>) // $math$
    last = m.index + tok.length
  }
  if (last < s.length) parts.push(s.slice(last))
  return parts
}

function Markdown({ md }: { md: string }) {
  const lines = md.split('\n')
  const blocks: React.ReactNode[] = []
  let i = 0, key = 0
  while (i < lines.length) {
    const line = lines[i]
    if (/^#{1,6}\s/.test(line)) {
      const level = line.match(/^#+/)![0].length
      const txt = line.replace(/^#+\s/, '')
      const cls = level <= 1 ? 'text-base font-bold mt-4' : level === 2 ? 'text-sm font-bold mt-4' : 'text-xs font-bold uppercase tracking-wider mt-3'
      blocks.push(<div key={key++} className={cls} style={{ color: 'var(--text)' }}>{inline(txt)}</div>)
      i++
    } else if (line.trim().startsWith('|')) {
      const rows: string[] = []
      while (i < lines.length && lines[i].trim().startsWith('|')) { rows.push(lines[i]); i++ }
      const cells = rows.map(r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim()))
      const header = cells[0]
      const body = cells.filter((_, r) => r >= 2) // skip |---| separator
      blocks.push(
        <div key={key++} className="overflow-x-auto my-2">
          <table className="text-[11px] border-collapse w-full">
            <thead>
              <tr>{header.map((h, c) => (
                <th key={c} className="text-left font-semibold px-2 py-1 border-b" style={{ color: 'var(--text-muted)', borderColor: 'var(--border)' }}>{inline(h)}</th>
              ))}</tr>
            </thead>
            <tbody>{body.map((row, r) => (
              <tr key={r}>{row.map((cell, c) => (
                <td key={c} className="px-2 py-1 border-b font-mono" style={{ color: 'var(--text)', borderColor: 'var(--border)' }}>{inline(cell)}</td>
              ))}</tr>
            ))}</tbody>
          </table>
        </div>
      )
    } else if (line.trim() === '') {
      i++
    } else {
      blocks.push(<p key={key++} className="text-[11px] leading-relaxed my-1.5" style={{ color: 'var(--text-muted)' }}>{inline(line)}</p>)
      i++
    }
  }
  return <>{blocks}</>
}

// ── Page ────────────────────────────────────────────────────────────────────────
/** A figure preview that shows a placeholder instead of a broken-image icon. */
function FigureImage({ src, alt }: { src: string; alt: string }) {
  const [failed, setFailed] = React.useState(false)
  if (failed) {
    return (
      <div className="w-full flex items-center justify-center text-xs"
           style={{ height: 180, color: '#6b7280', background: '#f3f4f6' }}>
        Preview unavailable ({alt}.png could not be loaded)
      </div>
    )
  }
  return <img src={src} alt={alt} className="w-full object-contain" style={{ maxHeight: 260 }}
              onError={() => setFailed(true)} />
}

export function Figures() {
  const [figs, setFigs] = useState<FigureInfo[]>([])
  const [statsMd, setStatsMd] = useState('')
  const [results, setResults] = useState<ResultSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)

  const load = async () => {
    setLoading(true); setErr(null)
    try {
      const [f, r] = await Promise.all([api.figures.list(), api.results.list().catch(() => ({ results: [] }))])
      setFigs(f.figures ?? []); setStatsMd(f.stats_md ?? ''); setResults(r.results ?? [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to load — is the stack running?')
    } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])

  const num = (v: unknown) => (typeof v === 'number' ? v : undefined)

  return (
    <div className="h-full overflow-y-auto p-6" style={{ color: 'var(--text)' }}>
      {/* Header */}
      <div className="flex items-start justify-between mb-5">
        <div>
          <h1 className="text-lg font-bold tracking-tight">Results &amp; Figures</h1>
          <p className="mt-1 text-xs" style={{ color: 'var(--text-muted)' }}>
            Publication figures, evaluation statistics, and saved experiment results — all generated from
            <code className="mx-1 font-mono">results/</code> via <code className="font-mono">make paper</code>.
          </p>
        </div>
        <button onClick={load}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-semibold border transition-colors hover:bg-white/[0.04]"
          style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} /> Refresh
        </button>
      </div>

      {err && (
        <div className="mb-4 text-[11px] rounded-lg border p-3" style={{ borderColor: 'var(--border)', color: 'var(--warning)' }}>
          {err}
        </div>
      )}

      {/* Publication figures */}
      <section className="mb-8">
        <h2 className="flex items-center gap-1.5 text-[10px] uppercase tracking-widest font-semibold mb-3" style={{ color: 'var(--text-dim)' }}>
          <ImageIcon size={12} /> Publication figures{figs.length ? ` (${figs.length})` : ''}
        </h2>
        {figs.length === 0 && !loading ? (
          <div className="text-[11px] rounded-lg border p-4" style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
            No figures yet. Run <code className="font-mono">make figures</code> (or <code className="font-mono">make paper</code>) to generate them from <code className="font-mono">results/</code>.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {figs.map(f => (
              <div key={f.name} className="rounded-xl border overflow-hidden" style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
                <a href={f.pdf ?? f.png} target="_blank" rel="noreferrer" className="block" style={{ background: '#ffffff' }}>
                  <FigureImage src={f.png} alt={f.name} />
                </a>
                <div className="flex items-center justify-between px-3 py-2 border-t" style={{ borderColor: 'var(--border)' }}>
                  <div className="flex flex-col">
                    <span className="text-[11px] font-semibold">{FIG_TITLE[f.name] ?? f.name}</span>
                    <span className="text-[9px] font-mono" style={{ color: 'var(--text-dim)' }}>{f.name}</span>
                  </div>
                  {f.pdf && (
                    <a href={f.pdf} target="_blank" rel="noreferrer"
                      className="flex items-center gap-1 text-[10px] font-semibold" style={{ color: 'var(--text-muted)' }}>
                      <FileText size={11} /> PDF
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Evaluation statistics */}
      {statsMd && (
        <section className="mb-8">
          <h2 className="flex items-center gap-1.5 text-[10px] uppercase tracking-widest font-semibold mb-3" style={{ color: 'var(--text-dim)' }}>
            <FileText size={12} /> Evaluation statistics
          </h2>
          <div className="rounded-xl border p-4" style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
            <Markdown md={statsMd} />
          </div>
        </section>
      )}

      {/* Saved experiment results */}
      <section>
        <h2 className="flex items-center gap-1.5 text-[10px] uppercase tracking-widest font-semibold mb-3" style={{ color: 'var(--text-dim)' }}>
          <Database size={12} /> Saved experiment results{results.length ? ` (${results.length})` : ''}
        </h2>
        {results.length === 0 ? (
          <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>No saved results yet (run an experiment).</div>
        ) : (
          <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border)' }}>
            <table className="w-full text-[11px]">
              <thead>
                <tr style={{ color: 'var(--text-dim)' }}>
                  {['File', 'Regime', 'Policy', 'Interactive p99', 'Compliance', 'Objective J'].map(h => (
                    <th key={h} className="text-left font-semibold px-3 py-2 border-b" style={{ borderColor: 'var(--border)' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="font-mono">
                {results.map(r => {
                  const m = r.meta as Record<string, any>
                  const pt = m.per_tier?.interactive
                  return (
                    <tr key={r.file} className="hover:bg-white/[0.03]">
                      <td className="px-3 py-1.5 border-b" style={{ borderColor: 'var(--border)' }}>{r.file.replace('.meta.json', '')}</td>
                      <td className="px-3 py-1.5 border-b" style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>{m.regime ?? '—'}</td>
                      <td className="px-3 py-1.5 border-b" style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>{m.policy ?? '—'}</td>
                      <td className="px-3 py-1.5 border-b" style={{ borderColor: 'var(--border)' }}>{num(pt?.p99) !== undefined ? `${pt.p99.toFixed(0)} ms` : '—'}</td>
                      <td className="px-3 py-1.5 border-b" style={{ borderColor: 'var(--border)' }}>{num(pt?.compliance) !== undefined ? `${(pt.compliance * 100).toFixed(1)}%` : '—'}</td>
                      <td className="px-3 py-1.5 border-b" style={{ borderColor: 'var(--border)' }}>{num(m.objective_J) !== undefined ? m.objective_J.toFixed(3) : '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
