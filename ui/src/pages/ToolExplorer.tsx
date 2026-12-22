import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, Play, Search, Settings2, ShieldAlert, Wrench, X } from 'lucide-react'
import { api, CatalogTool, Call, TIERS, Tier } from '../lib/api'
import { usePoll } from '../lib/poll'
import { ms, num } from '../lib/format'
import { act, Banner, Card, Confirm, Empty, ErrorNote, GradePill, LoadingRows, Pill, Segmented, Stat, TierLabel, toast } from '../components/ui'

export function ToolExplorer() {
  const cat = usePoll(() => api.toolsCatalog(), [], { intervalMs: 10000 })
  const [q, setQ] = useState('')
  const [upstream, setUpstream] = useState('all')
  const [effect, setEffect] = useState('all')
  const [sel, setSel] = useState<CatalogTool | null>(null)

  const tools = cat.data?.tools ?? []
  const upstreams = useMemo(() => Array.from(new Set(tools.map(t => t.upstream).filter(Boolean) as string[])).sort(), [tools])
  const filtered = useMemo(() => tools.filter(t =>
    (upstream === 'all' || t.upstream === upstream) &&
    (effect === 'all' || t.classification.effect_class === effect) &&
    (!q || `${t.name} ${t.real_name} ${t.description} ${t.classification.backend_id} ${t.upstream ?? ''}`.toLowerCase().includes(q.toLowerCase()))
  ), [tools, upstream, effect, q])

  const backendsCount = useMemo(() => new Set(tools.map(t => t.classification.backend_id)).size, [tools])
  const builtinCount = useMemo(() => tools.filter(t => !t.upstream || t.upstream === 'legacy').length, [tools])
  const scannedCount = useMemo(() => tools.filter(t => t.upstream_grade !== null).length, [tools])
  const flaggedCount = useMemo(() => tools.filter(t => t.findings.length > 0).length, [tools])

  return (
    <>
      <div className="page-head">
        <p>Inspect every tool exposed through the gateway, distinguish built-in target tools from registered servers, check backend classification policies, and run live test calls.</p>
      </div>

      <div className="grid stats">
        <Stat label="Exposed tools" icon={<Wrench size={13} />} value={cat.data ? num(tools.length, 0) : '—'}
              foot={cat.data ? `${tools.length - builtinCount} from servers · ${builtinCount} built-in` : 'loading catalog'} />
        <Stat label="Backend gates" value={cat.data ? num(backendsCount, 0) : '—'} foot="admission queues mapped" />
        <Stat label="Security scan state" icon={<ShieldAlert size={13} />}
              value={cat.data ? (scannedCount === 0 ? 'Unscanned' : flaggedCount ? `${flaggedCount} flagged` : 'Clean') : '—'}
              tone={flaggedCount ? 'warn' : scannedCount ? 'ok' : undefined}
              foot={!cat.data ? 'checking scans' : scannedCount === 0 ? 'built-in or unscanned tools only' : `${scannedCount} of ${tools.length} tool(s) from graded servers`} />
        <Stat label="Read / Write split" value={cat.data ? `${tools.filter(t => t.classification.effect_class === 'READ').length} / ${tools.filter(t => t.classification.effect_class !== 'READ').length}` : '—'}
              foot="annotated or inferred effect" />
      </div>

      <Card flush title={`Catalog${cat.data ? ` (${filtered.length})` : ''}`}
            actions={<>
              <Segmented label="Effect" value={effect} onChange={setEffect} options={[
                { value: 'all', label: 'All' }, { value: 'READ', label: 'READ' },
                { value: 'WRITE', label: 'WRITE' }, { value: 'EXTERNAL', label: 'EXTERNAL' },
              ]} />
              <select id="tool-filter-upstream" name="upstream" className="select sm" aria-label="Filter by server" value={upstream} onChange={e => setUpstream(e.target.value)}>
                <option value="all">All origins</option>
                {upstreams.map(u => <option key={u} value={u}>{u === 'legacy' ? 'Built-in target' : u}</option>)}
              </select>
              <div className="row" style={{ position: 'relative' }}>
                <Search size={14} className="dim" style={{ position: 'absolute', left: 9 }} />
                <input id="tool-search" name="toolSearch" className="input sm" style={{ paddingLeft: 28, width: 210 }} placeholder="Search tools, schemas…" value={q} onChange={e => setQ(e.target.value)} aria-label="Search tools" />
              </div>
            </>}>
        {cat.error ? <div className="card-body"><ErrorNote error={cat.error} onRetry={cat.refresh} /></div>
          : !cat.data ? <div className="card-body"><LoadingRows rows={6} /></div>
          : tools.length === 0 ? (
            <Empty icon={<Wrench size={18} />} title="No tools exposed yet">Connect an HTTP or stdio MCP server on Connected Servers (or launch with <code>--demo</code>) to browse and test tools.</Empty>
          ) : filtered.length === 0 ? (
            <Empty icon={<Search size={18} />} title="No tools match this filter" />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Tool</th><th>Origin</th><th>Backend Gate</th><th>Effect</th><th>Cost</th><th>Policy</th><th>Trust</th></tr></thead>
                <tbody>{filtered.map(t => {
                  const isBuiltin = !t.upstream || t.upstream === 'legacy'
                  return (
                    <tr key={t.name} className="clickable" onClick={() => setSel(t)}>
                      <td>
                        <div className="mono" style={{ fontWeight: 500 }}>{t.name}</div>
                        {t.description && <div className="dim truncate" style={{ maxWidth: 340 }}>{t.description}</div>}
                      </td>
                      <td>{isBuiltin ? <Pill tone="outline">Built-in target</Pill> : <Pill tone="accent">{t.upstream}</Pill>}</td>
                      <td className="mono">{t.classification.backend_id}</td>
                      <td><Pill tone={t.classification.effect_class === 'READ' ? 'outline' : 'warn'}>{t.classification.effect_class}</Pill></td>
                      <td className="mono">{t.classification.cost_class}</td>
                      <td><Pill tone="outline">{t.classification.policy_source}</Pill></td>
                      <td>{t.findings.length ? <Pill tone="warn">{t.findings.length} finding(s)</Pill> : t.upstream_grade ? <GradePill grade={t.upstream_grade} /> : <Pill tone="outline">Not scanned</Pill>}</td>
                    </tr>
                  )
                })}</tbody>
              </table>
            </div>
          )}
      </Card>

      {sel && <ToolDrawer tool={sel} onClose={() => setSel(null)} onUpdated={() => cat.refresh()} />}
    </>
  )
}

function ToolDrawer({ tool, onClose, onUpdated }: { tool: CatalogTool; onClose: () => void; onUpdated: () => void }) {
  const [tab, setTab] = useState<'test' | 'policy' | 'schema'>('test')
  const [argsText, setArgsText] = useState(() => {
    const props = (tool.inputSchema as { properties?: Record<string, { default?: unknown; type?: string }> } | undefined)?.properties ?? {}
    const sample: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(props)) {
      if (v && v.default !== undefined) sample[k] = v.default
    }
    return JSON.stringify(sample, null, 2)
  })
  const [tier, setTier] = useState<Tier>(tool.classification.default_tier ?? 'interactive')
  const [running, setRunning] = useState(false)
  const [confirmDanger, setConfirmDanger] = useState(false)
  const [result, setResult] = useState<{ response: Record<string, unknown>; trace: Call | null } | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const [backendId, setBackendId] = useState(tool.classification.backend_id)
  const [costClass, setCostClass] = useState<'S' | 'M' | 'L'>((tool.classification.cost_class as 'S' | 'M' | 'L') || 'M')
  const [effectClass, setEffectClass] = useState<'READ' | 'WRITE' | 'EXTERNAL'>((tool.classification.effect_class as 'READ' | 'WRITE' | 'EXTERNAL') || 'READ')

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const isDestructive = effectClass !== 'READ' || Boolean((tool.annotations as Record<string, unknown>)?.destructiveHint)
  const originLabel = !tool.upstream || tool.upstream === 'legacy' ? 'Built-in target' : tool.upstream

  const executeTest = async (confirm = false) => {
    setErr(null)
    let parsed: Record<string, unknown>
    try {
      parsed = argsText.trim() ? JSON.parse(argsText) : {}
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('Arguments must be a JSON object')
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Invalid JSON arguments')
      return
    }
    setRunning(true)
    try {
      const r = await api.testTool({ tool: tool.name, arguments: parsed, tier, confirm })
      setResult(r)
      toast(`Tool call finished (${r.trace ? ms(r.trace.total_ms) : 'ok'})`)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
    setRunning(false)
    setConfirmDanger(false)
  }

  const savePolicy = async () => {
    if (await act(() => api.setToolPolicy(tool.name, { backend_id: backendId.trim(), cost_class: costClass, effect_class: effectClass, default_tier: tier }), `Policy saved for ${tool.name}`)) {
      onUpdated()
    }
  }

  const clearPolicy = async () => {
    if (await act(() => api.deleteToolPolicy(tool.name), `Tool override cleared for ${tool.name}`)) {
      onUpdated()
    }
  }

  return (
    <>
      <div className="scrim" style={{ background: 'transparent' }} onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="Tool details">
        <div className="modal-head">
          <div>
            <h2 className="mono">{tool.name}</h2>
            <div className="dim">{originLabel} · gate <span className="mono">{tool.classification.backend_id}</span></div>
          </div>
          <button type="button" className="btn ghost icon sm" aria-label="Close" onClick={onClose}><X size={16} /></button>
        </div>

        <div className="modal-body" style={{ overflowY: 'auto' }}>
          {tool.description && <p className="muted" style={{ margin: 0 }}>{tool.description}</p>}

          {tool.findings.length > 0 && (
            <Banner tone="warn">
              <AlertTriangle size={14} />
              <span>{tool.findings.map(f => f.message).join(' · ')}</span>
            </Banner>
          )}

          <Segmented label="View" value={tab} onChange={setTab} options={[
            { value: 'test', label: <><Play size={12} />Test call</> },
            { value: 'policy', label: <><Settings2 size={12} />Policy</> },
            { value: 'schema', label: 'Schema' },
          ]} />

          {tab === 'test' && (
            <div className="stack">
              <label className="field">
                <span>Arguments (JSON object)</span>
                <textarea id="tool-test-args" name="arguments" className="textarea mono" rows={5} value={argsText} onChange={e => setArgsText(e.target.value)} />
              </label>
              <div className="field">
                <span>Priority tier</span>
                <Segmented label="Tier" value={tier} onChange={setTier} options={TIERS.map(t => ({ value: t, label: <TierLabel tier={t} /> }))} />
              </div>
              {err && <Banner tone="err">{err}</Banner>}
              <button type="button" className="btn primary" disabled={running}
                      onClick={() => isDestructive ? setConfirmDanger(true) : executeTest(false)}>
                <Play size={14} />{running ? 'Running through QoS gate…' : isDestructive ? `Run ${effectClass} test call…` : 'Run test call'}
              </button>

              {result && (
                <Card title="Execution result" sub={result.trace ? `${ms(result.trace.total_ms)} total · ${ms(result.trace.queue_ms)} queue · ${ms(result.trace.exec_ms)} exec` : undefined}>
                  <div className="row" style={{ marginBottom: 8 }}>
                    {result.trace?.ok ? <Pill tone="ok"><CheckCircle2 size={11} />ok</Pill> : <Pill tone="err">error</Pill>}
                    {result.trace?.backend && <Pill tone="outline">{result.trace.backend}</Pill>}
                  </div>
                  <pre className="code-block" style={{ maxHeight: 240, overflowY: 'auto' }}>{JSON.stringify(result.response, null, 2)}</pre>
                </Card>
              )}
            </div>
          )}

          {tab === 'policy' && (
            <div className="stack">
              <label className="field">
                <span>Backend admission gate ID</span>
                <input id="tool-policy-backend" name="backendId" className="input mono" value={backendId} onChange={e => setBackendId(e.target.value)} />
                <span className="hint">Assign a shared backend ID (e.g. github-api, postgres) to pool contention together.</span>
              </label>
              <div className="grid two">
                <label className="field">
                  <span>Effect class</span>
                  <select id="tool-policy-effect" name="effectClass" className="select" value={effectClass} onChange={e => setEffectClass(e.target.value as 'READ' | 'WRITE' | 'EXTERNAL')}>
                    <option value="READ">READ</option>
                    <option value="WRITE">WRITE</option>
                    <option value="EXTERNAL">EXTERNAL</option>
                  </select>
                </label>
                <label className="field">
                  <span>Cost class</span>
                  <select id="tool-policy-cost" name="costClass" className="select" value={costClass} onChange={e => setCostClass(e.target.value as 'S' | 'M' | 'L')}>
                    <option value="S">S (small)</option>
                    <option value="M">M (medium)</option>
                    <option value="L">L (heavy)</option>
                  </select>
                </label>
              </div>
              <div className="row">
                <button type="button" className="btn primary" onClick={savePolicy} disabled={!backendId.trim()}>Save override</button>
                {tool.classification.policy_source === 'override' && (
                  <button type="button" className="btn ghost" onClick={clearPolicy}>Clear override</button>
                )}
              </div>
            </div>
          )}

          {tab === 'schema' && (
            <div className="stack">
              <div className="nav-label" style={{ padding: 0 }}>inputSchema</div>
              <pre className="code-block">{JSON.stringify(tool.inputSchema, null, 2)}</pre>
              {Object.keys(tool.annotations ?? {}).length > 0 && (
                <>
                  <div className="nav-label" style={{ padding: 0 }}>Annotations</div>
                  <pre className="code-block">{JSON.stringify(tool.annotations, null, 2)}</pre>
                </>
              )}
            </div>
          )}
        </div>
      </aside>

      {confirmDanger && (
        <Confirm title={`Execute ${effectClass} tool ${tool.name}?`} danger confirm="Execute call"
                 body={<>This tool is classified as <b>{effectClass}</b>{Boolean((tool.annotations as Record<string, unknown>)?.destructiveHint) ? ' (destructiveHint=true)' : ''}. Running it sends a live <code>tools/call</code> to <b>{originLabel}</b>.</>}
                 onClose={() => setConfirmDanger(false)} onConfirm={() => executeTest(true)} />
      )}
    </>
  )
}
