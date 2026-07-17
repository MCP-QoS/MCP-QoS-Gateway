import React, { useEffect, useState, useCallback } from 'react';
import {
  api, Scorecard, GuardedServer, TrustState, ScanSource, Severity, Finding,
  DiscoveredAgent, DiscoveredServer,
} from '../../services/api';
import {
  ShieldCheck, ShieldAlert, ScanLine, Plug, Trash2, RefreshCw, AlertTriangle, Radio,
  Cpu, Search,
} from 'lucide-react';

// Grade → colour. A/B good, C/D caution, F bad. Uses the app's semantic tokens.
const GRADE_COLOR: Record<string, string> = {
  A: 'var(--ok)', B: 'var(--ok)', C: 'var(--hot)', D: 'var(--hot)', F: 'var(--bad)',
};
const SEV_COLOR: Record<Severity, string> = {
  critical: 'var(--bad)', high: 'var(--bad)', medium: 'var(--hot)',
  low: 'var(--dim)', info: 'var(--dim)',
};
const SEV_ORDER: Severity[] = ['critical', 'high', 'medium', 'low', 'info'];

function SevBadge({ sev }: { sev: Severity }) {
  return (
    <span
      className="px-1.5 py-0.5 rounded text-[10px] font-bold uppercase tracking-wide shrink-0"
      style={{ background: `color-mix(in srgb, ${SEV_COLOR[sev]} 18%, transparent)`, color: SEV_COLOR[sev] }}
    >
      {sev}
    </span>
  );
}

function GradeBadge({ grade, size = 'lg' }: { grade: string; size?: 'lg' | 'sm' }) {
  const c = GRADE_COLOR[grade] ?? 'var(--dim)';
  const dim = size === 'lg' ? 'w-16 h-16 text-4xl' : 'w-9 h-9 text-lg';
  return (
    <div
      className={`${dim} rounded-xl flex items-center justify-center font-bold shrink-0`}
      style={{ background: `color-mix(in srgb, ${c} 15%, transparent)`, color: c, border: `1px solid ${c}` }}
    >
      {grade}
    </div>
  );
}

function ScorecardView({ card }: { card: Scorecard }) {
  if (card.error) {
    return (
      <div className="flex items-start gap-2 text-sm" style={{ color: 'var(--bad)' }}>
        <AlertTriangle size={16} className="mt-0.5 shrink-0" />
        <span>Scan failed: {card.error}</span>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-4">
        <GradeBadge grade={card.grade} />
        <div className="min-w-0">
          <div className="text-sm font-semibold text-text truncate">{card.server}</div>
          <div className="text-xs text-muted mt-0.5">
            Score {card.score}/100 · {card.n_tools} tools · transport {card.transport}
          </div>
          <div className="flex gap-2 mt-1.5 flex-wrap">
            {SEV_ORDER.map(sev => {
              const n = card.findings_by_severity[sev];
              return n ? (
                <span key={sev} className="text-[11px]" style={{ color: SEV_COLOR[sev] }}>
                  {n} {sev}
                </span>
              ) : null;
            })}
          </div>
        </div>
      </div>
      <div className="text-xs text-muted">{card.summary}</div>
      {card.findings.length > 0 && (
        <div className="flex flex-col gap-1.5 max-h-80 overflow-y-auto pr-1">
          {card.findings.map((f: Finding, i) => (
            <div key={i} className="flex items-start gap-2 py-1.5 border-b border-border last:border-b-0">
              <SevBadge sev={f.severity} />
              <div className="min-w-0 flex-1">
                <div className="text-xs text-text">
                  <span className="font-mono" style={{ color: 'var(--dim)' }}>{f.code}</span>
                  {f.tool && <span className="text-muted"> · {f.tool}</span>}
                </div>
                <div className="text-xs text-muted mt-0.5">{f.message}</div>
                {f.evidence && (
                  <div className="text-[11px] mt-0.5 font-mono truncate" style={{ color: 'var(--dim)' }}>
                    evidence: {f.evidence}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Security() {
  const [source, setSource] = useState<ScanSource>('file');
  const [target, setTarget] = useState('examples/poisoned_tools.json');
  const [name, setName] = useState('');
  const [scanning, setScanning] = useState(false);
  const [card, setCard] = useState<Scorecard | null>(null);
  const [servers, setServers] = useState<GuardedServer[]>([]);
  const [trust, setTrust] = useState<TrustState | null>(null);
  const [agents, setAgents] = useState<DiscoveredAgent[]>([]);
  const [scanningKey, setScanningKey] = useState<string | null>(null);

  const refreshServers = useCallback(async () => {
    try { setServers((await api.trust.servers()).servers); } catch { /* ignore */ }
  }, []);

  const refreshTrust = useCallback(async () => {
    try { setTrust(await api.trust.state()); } catch { /* ignore */ }
  }, []);

  const refreshAgents = useCallback(async () => {
    try { setAgents((await api.agents.discover()).agents); } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    refreshServers();
    refreshTrust();
    refreshAgents();
    const t = setInterval(refreshTrust, 2000);
    return () => clearInterval(t);
  }, [refreshServers, refreshTrust, refreshAgents]);

  const scanDiscovered = async (s: DiscoveredServer) => {
    const key = `${s.agent}:${s.name}`;
    setScanningKey(key);
    setCard(null);
    const source: ScanSource = s.transport === 'stdio' ? 'stdio' : 'http';
    try {
      setCard(await api.trust.scan({ source, target: s.target, name: `${s.name} (${s.agent})` }));
    } catch (e: any) {
      setCard({ error: String(e?.message ?? e), server: s.name, grade: 'F', score: 0,
        n_tools: 0, transport: s.transport, findings_by_severity: {}, findings: [], summary: '' });
    } finally {
      setScanningKey(null);
    }
  };

  const doScan = async () => {
    setScanning(true);
    setCard(null);
    try {
      setCard(await api.trust.scan({ source, target, name: name || undefined }));
    } catch (e: any) {
      setCard({
        error: String(e?.message ?? e), server: target, grade: 'F', score: 0,
        n_tools: 0, transport: source, findings_by_severity: {}, findings: [], summary: '',
      });
    } finally {
      setScanning(false);
    }
  };

  const doConnect = async () => {
    setScanning(true);
    try {
      const res = await api.trust.connect({ source, target, name: name || undefined });
      setCard(res.scorecard);
      await refreshServers();
    } catch (e: any) {
      setCard({
        error: String(e?.message ?? e), server: target, grade: 'F', score: 0,
        n_tools: 0, transport: source, findings_by_severity: {}, findings: [], summary: '',
      });
    } finally {
      setScanning(false);
    }
  };

  const disconnect = async (n: string) => {
    try { setServers((await api.trust.disconnect(n)).servers); } catch { /* ignore */ }
  };

  const modeColor = trust?.trust_enabled ? 'var(--ok)' : 'var(--dim)';
  const proxyOffline = trust && (trust as any).proxy_online === false;

  return (
    <div className="p-6 max-w-6xl mx-auto flex flex-col gap-5">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-text flex items-center gap-2">
            <ShieldCheck size={20} /> Security &amp; Trust
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Scan MCP servers for tool-poisoning &amp; rug-pulls, grade them A–F, and watch the
            proxy risk-gate live tool calls.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className="px-2.5 py-1 rounded-md border border-border flex items-center gap-1.5"
                style={{ color: modeColor }}>
            <span className="w-1.5 h-1.5 rounded-full" style={{ background: modeColor }} />
            trust {trust?.trust_enabled ? 'ON' : 'OFF'} · {trust?.mode ?? '—'}
          </span>
        </div>
      </div>

      {/* Row: scan form + result */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Scan form */}
        <div className="rounded-xl border border-border bg-surface p-5 flex flex-col gap-3">
          <div className="text-sm font-semibold text-text flex items-center gap-2">
            <ScanLine size={16} /> Scan a server
          </div>
          <div className="flex gap-2">
            {(['http', 'stdio', 'file'] as ScanSource[]).map(s => (
              <button
                key={s}
                onClick={() => setSource(s)}
                className="px-3 py-1.5 rounded-md text-xs font-medium border transition-colors"
                style={source === s
                  ? { background: 'var(--surface-2)', color: 'var(--text)', borderColor: 'var(--border-strong)' }
                  : { color: 'var(--text-muted)', borderColor: 'transparent' }}
              >
                {s}
              </button>
            ))}
          </div>
          <input
            value={target}
            onChange={e => setTarget(e.target.value)}
            placeholder={source === 'http' ? 'http://127.0.0.1:8010/mcp'
              : source === 'stdio' ? 'npx -y @modelcontextprotocol/server-filesystem /tmp'
              : 'examples/poisoned_tools.json'}
            className="w-full px-3 py-2 rounded-md text-sm bg-bg border border-border text-text font-mono outline-none focus:border-border-strong"
          />
          <input
            value={name}
            onChange={e => setName(e.target.value)}
            placeholder="label (optional)"
            className="w-full px-3 py-2 rounded-md text-sm bg-bg border border-border text-text outline-none focus:border-border-strong"
          />
          <div className="flex gap-2">
            <button
              onClick={doScan}
              disabled={scanning || !target}
              className="flex-1 px-3 py-2 rounded-md font-bold text-xs bg-interactive text-bg hover:bg-interactive/90 transition-colors disabled:opacity-40 flex items-center justify-center gap-1.5"
            >
              {scanning ? <RefreshCw size={13} className="animate-spin" /> : <ScanLine size={13} />}
              SCAN
            </button>
            <button
              onClick={doConnect}
              disabled={scanning || !target}
              className="px-3 py-2 rounded-md font-bold text-xs border border-border-strong text-text hover:bg-surface-2 transition-colors disabled:opacity-40 flex items-center gap-1.5"
            >
              <Plug size={13} /> GUARD
            </button>
          </div>
          <p className="text-[11px] text-dim">
            SCAN grades read-only. GUARD also pins the tool definitions so a later re-scan
            catches silent “rug-pull” changes. No tool is ever executed.
          </p>
        </div>

        {/* Result */}
        <div className="rounded-xl border border-border bg-surface p-5 min-h-[220px]">
          {card
            ? <ScorecardView card={card} />
            : <div className="h-full flex items-center justify-center text-sm text-dim">
                Scan a server to see its trust scorecard.
              </div>}
        </div>
      </div>

      {/* Installed agents & their configured MCP servers */}
      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="flex items-center justify-between mb-3">
          <div className="text-sm font-semibold text-text flex items-center gap-2">
            <Cpu size={16} /> Your agents &amp; their MCP servers
          </div>
          <button onClick={refreshAgents} className="text-dim hover:text-text transition-colors">
            <RefreshCw size={14} />
          </button>
        </div>
        <p className="text-[11px] text-dim mb-3">
          Discovered from local config files (Claude Code, Claude Desktop, Cursor, Codex,
          Windsurf, Continue…). These are the servers your agents already trust — scan any of them.
        </p>
        {agents.length === 0
          ? <div className="text-sm text-dim py-4 text-center">
              No agent configs found on this machine.
            </div>
          : <div className="flex flex-col gap-3">
              {agents.map(a => (
                <div key={a.agent}>
                  <div className="text-xs font-semibold text-text mb-1 flex items-center gap-2">
                    {a.agent}
                    <span className="text-dim font-normal">{a.servers.length} server{a.servers.length === 1 ? '' : 's'}</span>
                  </div>
                  {a.servers.length === 0
                    ? <div className="text-[11px] text-dim pl-1">no MCP servers configured</div>
                    : <div className="flex flex-col gap-1">
                        {a.servers.map(s => {
                          const key = `${a.agent}:${s.name}`;
                          return (
                            <div key={key} className="flex items-center gap-2 py-1.5 border-b border-border last:border-b-0">
                              <span className="text-[10px] px-1.5 py-0.5 rounded bg-surface-2 text-muted uppercase shrink-0">{s.transport}</span>
                              <div className="min-w-0 flex-1">
                                <div className="text-xs text-text truncate">{s.name} <span className="text-dim">· {s.scope}</span></div>
                                <div className="text-[11px] text-muted truncate font-mono">{s.target}</div>
                              </div>
                              <button
                                onClick={() => scanDiscovered(s)}
                                disabled={scanningKey === key || s.transport === 'sse'}
                                className="px-2.5 py-1 rounded-md text-[11px] font-bold border border-border-strong text-text hover:bg-surface-2 transition-colors disabled:opacity-40 flex items-center gap-1 shrink-0"
                              >
                                {scanningKey === key ? <RefreshCw size={11} className="animate-spin" /> : <Search size={11} />}
                                SCAN
                              </button>
                            </div>
                          );
                        })}
                      </div>}
                </div>
              ))}
            </div>}
      </div>

      {/* Guarded servers */}
      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="flex items-center justify-between mb-3">
          <div className="text-sm font-semibold text-text flex items-center gap-2">
            <ShieldCheck size={16} /> Guarded servers
          </div>
          <button onClick={refreshServers} className="text-dim hover:text-text transition-colors">
            <RefreshCw size={14} />
          </button>
        </div>
        {servers.length === 0
          ? <div className="text-sm text-dim py-4 text-center">
              No guarded servers yet. Scan one and press GUARD to add it.
            </div>
          : <div className="flex flex-col gap-2">
              {servers.map(s => (
                <div key={s.name} className="flex items-center gap-3 py-2 border-b border-border last:border-b-0">
                  <GradeBadge grade={s.grade} size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-text truncate">{s.name}</div>
                    <div className="text-xs text-muted truncate">
                      {s.n_tools} tools · {s.n_findings} findings · {s.transport}
                    </div>
                  </div>
                  <button onClick={() => disconnect(s.name)}
                          className="text-dim hover:text-bad transition-colors shrink-0">
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>}
      </div>

      {/* Live trust decisions */}
      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="flex items-center justify-between mb-3">
          <div className="text-sm font-semibold text-text flex items-center gap-2">
            <Radio size={16} /> Live trust decisions
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span style={{ color: 'var(--bad)' }}>{trust?.blocked ?? 0} blocked</span>
            <span style={{ color: 'var(--hot)' }}>{trust?.reviewed ?? 0} review</span>
          </div>
        </div>
        {proxyOffline
          ? <div className="text-sm text-dim py-4 text-center flex items-center justify-center gap-2">
              <ShieldAlert size={15} /> Proxy offline — start the stack on the Dashboard to see live gating.
            </div>
          : !trust?.recent?.length
            ? <div className="text-sm text-dim py-4 text-center">
                No decisions yet. Route agent traffic through the proxy at <span className="font-mono">/mcp</span>.
              </div>
            : <div className="flex flex-col gap-1 max-h-72 overflow-y-auto font-mono text-xs">
                {trust.recent.slice().reverse().map((d, i) => {
                  const action = String(d.action ?? '');
                  const ac = action === 'block' ? 'var(--bad)'
                    : action === 'review' ? 'var(--hot)' : 'var(--dim)';
                  return (
                    <div key={i} className="flex items-center gap-2 py-1 border-b border-border last:border-b-0">
                      <span className="uppercase font-bold shrink-0 w-14" style={{ color: ac }}>{action || '—'}</span>
                      <span className="text-text shrink-0">{String(d.tool ?? '')}</span>
                      {d.risk != null && <span className="text-muted">risk {String(d.risk)}</span>}
                      <span className="text-dim truncate">{String(d.reason ?? '')}</span>
                    </div>
                  );
                })}
              </div>}
      </div>
    </div>
  );
}
