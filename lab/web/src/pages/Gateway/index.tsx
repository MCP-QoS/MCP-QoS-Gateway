import React, { useEffect, useState, useCallback } from 'react';
import { api, Upstream, AgentSession, Transport, Scorecard, Severity, AssignmentState } from '../../services/api';
import { Tier } from '../../types';
import {
  Server, Plug, Trash2, RefreshCw, Users, ShieldCheck, ShieldAlert,
  AlertTriangle, ChevronDown, ChevronRight, Radio, SlidersHorizontal, Lock, LockOpen,
} from 'lucide-react';

const TIER_COLOR: Record<Tier, string> = {
  interactive: 'var(--ok)', batch: 'var(--hot)', background: 'var(--dim)',
};
const TIERS: Tier[] = ['interactive', 'batch', 'background'];

const GRADE_COLOR: Record<string, string> = {
  A: 'var(--ok)', B: 'var(--ok)', C: 'var(--hot)', D: 'var(--hot)', F: 'var(--bad)',
};
const SEV_COLOR: Record<Severity, string> = {
  critical: 'var(--bad)', high: 'var(--bad)', medium: 'var(--hot)',
  low: 'var(--dim)', info: 'var(--dim)',
};
const STATUS_COLOR: Record<string, string> = {
  ready: 'var(--ok)', quarantined: 'var(--hot)', failed: 'var(--bad)', connecting: 'var(--dim)',
};

function StatusPill({ status }: { status: string }) {
  const c = STATUS_COLOR[status] ?? 'var(--dim)';
  return (
    <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wide"
          style={{ background: `color-mix(in srgb, ${c} 16%, transparent)`, color: c }}>
      {status}
    </span>
  );
}

function GradeChip({ grade }: { grade: string | null }) {
  if (!grade) return null;
  const c = GRADE_COLOR[grade] ?? 'var(--dim)';
  return (
    <span className="w-6 h-6 rounded-md flex items-center justify-center text-xs font-bold shrink-0"
          style={{ background: `color-mix(in srgb, ${c} 15%, transparent)`, color: c, border: `1px solid ${c}` }}>
      {grade}
    </span>
  );
}

function UpstreamRow({ up, onDisconnect }: { up: Upstream; onDisconnect: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-b border-border last:border-b-0">
      <div className="flex items-center gap-3 py-2.5">
        <button onClick={() => setOpen(o => !o)} className="text-dim hover:text-text shrink-0">
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
        <GradeChip grade={up.grade} />
        <div className="min-w-0 flex-1">
          <div className="text-sm text-text truncate flex items-center gap-2">
            {up.name}
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-surface-2 text-muted uppercase">{up.transport}</span>
            {up.drift && (
              <span className="text-[10px] px-1.5 py-0.5 rounded font-bold uppercase flex items-center gap-0.5"
                    style={{ background: 'color-mix(in srgb, var(--bad) 18%, transparent)', color: 'var(--bad)' }}>
                <ShieldAlert size={10} /> rug-pull
              </span>
            )}
          </div>
          <div className="text-xs text-muted truncate font-mono">{up.target}</div>
          {up.detail && <div className="text-[11px] mt-0.5" style={{ color: up.drift ? 'var(--bad)' : 'var(--hot)' }}>{up.detail}</div>}
        </div>
        <div className="text-xs text-muted shrink-0">{up.n_tools} tools</div>
        <StatusPill status={up.status} />
        <button onClick={() => onDisconnect(up.id)} className="text-dim hover:text-bad transition-colors shrink-0">
          <Trash2 size={14} />
        </button>
      </div>
      {open && up.tools.length > 0 && (
        <div className="pb-2.5 pl-10 flex flex-wrap gap-1.5">
          {up.tools.map(t => (
            <span key={t} className="text-[11px] px-2 py-0.5 rounded font-mono bg-bg border border-border text-muted">
              {t}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function TierCell({ value, onChange, enforce }: {
  value: Tier | ''; onChange: (t: Tier | null) => void; enforce: boolean;
}) {
  const blocked = enforce && !value;
  return (
    <select
      value={value}
      onChange={e => onChange((e.target.value || null) as Tier | null)}
      className="w-full text-[11px] rounded px-1 py-1 bg-bg border outline-none cursor-pointer font-medium"
      style={{
        color: value ? TIER_COLOR[value] : (blocked ? 'var(--bad)' : 'var(--dim)'),
        borderColor: value ? `color-mix(in srgb, ${TIER_COLOR[value]} 45%, transparent)`
                           : (blocked ? 'color-mix(in srgb, var(--bad) 40%, transparent)' : 'var(--border)'),
      }}
      title={blocked ? 'enforce is ON — this agent is blocked from this tool' : undefined}
    >
      <option value="">{blocked ? '— blocked' : '— none'}</option>
      {TIERS.map(t => <option key={t} value={t}>{t}</option>)}
    </select>
  );
}

function AssignmentMatrix() {
  const [st, setSt] = useState<AssignmentState | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try { setSt(await api.gateway.assignments()); } catch { /* ignore */ }
  }, []);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, [refresh]);

  const setBinding = async (agent: string, tool: string, tier: Tier | null) => {
    setBusy(true);
    try { setSt(await api.gateway.setAssignment(agent, tool, tier)); }
    catch { /* ignore */ } finally { setBusy(false); }
  };
  const toggleEnforce = async () => {
    if (!st) return;
    setBusy(true);
    try { setSt(await api.gateway.setAssignmentConfig({ enforce: !st.enforce })); }
    catch { /* ignore */ } finally { setBusy(false); }
  };

  const agents = st?.agents ?? [];
  const servers = (st?.servers ?? []).filter(s => s.tools.length > 0);
  const enforce = st?.enforce ?? false;
  const hasMatrix = agents.length > 0 && servers.length > 0;

  return (
    <div className="rounded-xl border border-border bg-surface p-5">
      <div className="flex items-center justify-between mb-1">
        <div className="text-sm font-semibold text-text flex items-center gap-2">
          <SlidersHorizontal size={16} /> Tool assignments & tiers
        </div>
        <button onClick={toggleEnforce} disabled={busy || !st}
          className="px-2.5 py-1 rounded-md text-[11px] font-bold border transition-colors flex items-center gap-1 disabled:opacity-40"
          style={enforce
            ? { background: 'color-mix(in srgb, var(--bad) 16%, transparent)', color: 'var(--bad)', borderColor: 'color-mix(in srgb, var(--bad) 45%, transparent)' }
            : { color: 'var(--muted)', borderColor: 'var(--border-strong)' }}>
          {enforce ? <Lock size={11} /> : <LockOpen size={11} />}
          ENFORCE {enforce ? 'ON' : 'OFF'}
        </button>
      </div>
      <p className="text-[11px] text-dim mb-3">
        Assign each fronted tool to your agents and pick the QoS tier it runs at. The gateway
        derives the tier from this table, so an agent <em>can't self-promote</em> to interactive.
        {' '}<span style={{ color: enforce ? 'var(--bad)' : 'var(--muted)' }}>
          {enforce ? 'ENFORCE ON: unassigned agent→tool pairs are blocked.'
                   : 'ENFORCE OFF: unassigned pairs are allowed and fall back to the request-header tier.'}
        </span>
      </p>

      {!st ? (
        <div className="text-sm text-dim py-4 text-center">Loading…</div>
      ) : !hasMatrix ? (
        <div className="text-sm text-dim py-4 text-center">
          {agents.length === 0
            ? 'No agents have connected yet — assignments appear once an agent handshakes.'
            : 'No tools to assign — connect a server above.'}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr>
                <th className="text-left font-medium text-dim px-2 py-1.5 sticky left-0 bg-surface">tool</th>
                {agents.map(a => (
                  <th key={a} className="text-center font-mono text-text px-2 py-1.5 min-w-[110px]">{a}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {servers.map(srv => (
                <React.Fragment key={srv.server}>
                  <tr>
                    <td colSpan={agents.length + 1}
                        className="text-[10px] uppercase tracking-wide text-dim pt-3 pb-1 px-2 font-semibold">
                      {srv.server}
                    </td>
                  </tr>
                  {srv.tools.map(tool => (
                    <tr key={tool} className="border-t border-border">
                      <td className="font-mono text-muted px-2 py-1 sticky left-0 bg-surface whitespace-nowrap">{tool}</td>
                      {agents.map(a => (
                        <td key={a} className="px-1 py-1">
                          <TierCell
                            value={(st.bindings[a]?.[tool] ?? '') as Tier | ''}
                            enforce={enforce}
                            onChange={t => setBinding(a, tool, t)}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex items-center gap-4 mt-3 text-[10px]">
        {TIERS.map(t => (
          <span key={t} className="flex items-center gap-1" style={{ color: TIER_COLOR[t] }}>
            <span className="w-2 h-2 rounded-full" style={{ background: TIER_COLOR[t] }} /> {t}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Gateway() {
  const [transport, setTransport] = useState<Transport>('stdio');
  const [target, setTarget] = useState('npx -y @modelcontextprotocol/server-filesystem /tmp');
  const [name, setName] = useState('');
  const [connecting, setConnecting] = useState(false);
  const [lastResult, setLastResult] = useState<{ ok: boolean; msg: string } | null>(null);
  const [lastScan, setLastScan] = useState<Scorecard | null>(null);
  const [upstreams, setUpstreams] = useState<Upstream[]>([]);
  const [sessions, setSessions] = useState<AgentSession[]>([]);
  const [proxyOnline, setProxyOnline] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const u = await api.gateway.upstreams();
      setUpstreams(u.upstreams);
      setProxyOnline(u.proxy_online !== false);
    } catch { setProxyOnline(false); }
    try { setSessions((await api.gateway.sessions()).recent); } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [refresh]);

  const doConnect = async () => {
    setConnecting(true);
    setLastResult(null);
    setLastScan(null);
    try {
      const res = await api.gateway.connect({ transport, target, name: name || undefined });
      setLastScan(res.scorecard ?? null);
      if (res.error) {
        setLastResult({ ok: false, msg: res.error });
      } else {
        const u = res.upstream;
        const scanned = u.grade ? `scanned grade ${u.grade}` : 'scanned';
        setLastResult({
          ok: u.status === 'ready',
          msg: u.status === 'ready'
            ? `Connected “${u.name}” — ${scanned}, ${u.n_tools} tools now served.`
            : u.status === 'quarantined'
              ? `“${u.name}” quarantined — ${u.detail}`
              : `Failed: ${u.detail}`,
        });
      }
      await refresh();
    } catch (e: any) {
      setLastResult({ ok: false, msg: String(e?.message ?? e) });
    } finally {
      setConnecting(false);
    }
  };

  const disconnect = async (id: string) => {
    try { setUpstreams((await api.gateway.disconnect(id)).upstreams); } catch { /* ignore */ }
  };

  const [rescanning, setRescanning] = useState(false);
  const [rescanMsg, setRescanMsg] = useState<string | null>(null);
  const doRescan = async () => {
    setRescanning(true);
    setRescanMsg(null);
    try {
      const res = await api.gateway.rescan();
      setUpstreams(res.upstreams);
      setRescanMsg(res.events.length
        ? `${res.events.length} change(s) detected: ${res.events.map(e => `${e.server} (${e.change})`).join(', ')}`
        : 'All servers unchanged since last scan.');
    } catch {
      setRescanMsg('Re-scan failed (proxy offline?).');
    } finally {
      setRescanning(false);
    }
  };

  const ready = upstreams.filter(u => u.status === 'ready').length;
  const totalTools = upstreams.filter(u => u.status === 'ready').reduce((n, u) => n + u.n_tools, 0);

  return (
    <div className="p-6 max-w-6xl mx-auto flex flex-col gap-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-text flex items-center gap-2">
            <Server size={20} /> MCP Gateway
          </h1>
          <p className="text-sm text-muted mt-0.5">
            Connect real MCP servers behind one guarded endpoint. Each is trust-scanned at
            connect time; agents point at <span className="font-mono">/mcp</span> and reach them all.
          </p>
        </div>
        <div className="text-xs text-right">
          <div className="text-text font-semibold">{ready} server{ready === 1 ? '' : 's'} · {totalTools} tools</div>
          <div className="text-dim">{sessions.length} recent agent connection{sessions.length === 1 ? '' : 's'}</div>
        </div>
      </div>

      {!proxyOnline && (
        <div className="rounded-xl border border-border bg-surface p-3 flex items-center gap-2 text-sm"
             style={{ color: 'var(--hot)' }}>
          <ShieldAlert size={16} /> Proxy offline — start the stack on the Dashboard, then connect servers here.
        </div>
      )}

      {/* Connect form */}
      <div className="rounded-xl border border-border bg-surface p-5 flex flex-col gap-3">
        <div className="text-sm font-semibold text-text flex items-center gap-2">
          <Plug size={16} /> Connect a server
        </div>
        <div className="flex gap-2">
          {(['stdio', 'http'] as Transport[]).map(t => (
            <button key={t} onClick={() => {
              setTransport(t);
              setTarget(t === 'stdio' ? 'npx -y @modelcontextprotocol/server-filesystem /tmp'
                                      : 'http://127.0.0.1:8001/mcp');
            }}
              className="px-3 py-1.5 rounded-md text-xs font-medium border transition-colors"
              style={transport === t
                ? { background: 'var(--surface-2)', color: 'var(--text)', borderColor: 'var(--border-strong)' }
                : { color: 'var(--text-muted)', borderColor: 'transparent' }}>
              {t}
            </button>
          ))}
        </div>
        <input value={target} onChange={e => setTarget(e.target.value)}
          placeholder={transport === 'stdio' ? 'npx -y @modelcontextprotocol/server-filesystem /path' : 'http://host/mcp'}
          className="w-full px-3 py-2 rounded-md text-sm bg-bg border border-border text-text font-mono outline-none focus:border-border-strong" />
        <div className="flex gap-2">
          <input value={name} onChange={e => setName(e.target.value)} placeholder="label (optional)"
            className="flex-1 px-3 py-2 rounded-md text-sm bg-bg border border-border text-text outline-none focus:border-border-strong" />
          <button onClick={doConnect} disabled={connecting || !target}
            className="px-4 py-2 rounded-md font-bold text-xs bg-interactive text-bg hover:bg-interactive/90 transition-colors disabled:opacity-40 flex items-center gap-1.5">
            {connecting ? <RefreshCw size={13} className="animate-spin" /> : <Plug size={13} />}
            CONNECT
          </button>
        </div>
        {lastResult && (
          <div className="flex items-start gap-2 text-xs" style={{ color: lastResult.ok ? 'var(--ok)' : 'var(--bad)' }}>
            {lastResult.ok ? <ShieldCheck size={14} className="mt-0.5 shrink-0" />
                           : <AlertTriangle size={14} className="mt-0.5 shrink-0" />}
            <span>{lastResult.msg}</span>
          </div>
        )}
        {lastScan && !lastScan.error && (
          <div className="rounded-lg border border-border bg-bg p-3 flex flex-col gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="font-semibold text-text">Connect-time scan</span>
              <span className="px-1.5 py-0.5 rounded text-[10px] font-bold"
                    style={{ background: `color-mix(in srgb, ${GRADE_COLOR[lastScan.grade] ?? 'var(--dim)'} 16%, transparent)`,
                             color: GRADE_COLOR[lastScan.grade] ?? 'var(--dim)' }}>
                GRADE {lastScan.grade} · {lastScan.score}/100
              </span>
              <span className="text-dim">{lastScan.n_tools} tools scanned</span>
            </div>
            {lastScan.findings.length === 0
              ? <div className="text-[11px] text-dim">No poisoning, annotation, or rug-pull findings.</div>
              : <div className="flex flex-col gap-1 max-h-40 overflow-y-auto">
                  {lastScan.findings.map((f, i) => (
                    <div key={i} className="flex items-start gap-2 text-[11px]">
                      <span className="uppercase font-bold shrink-0" style={{ color: SEV_COLOR[f.severity] }}>{f.severity}</span>
                      <span className="text-muted min-w-0"><span className="font-mono text-dim">{f.code}</span> {f.message}</span>
                    </div>
                  ))}
                </div>}
          </div>
        )}
        <p className="text-[11px] text-dim">
          Connecting runs the MCP handshake, pulls the tool list, and trust-scans it before any
          tool is exposed. Under a guard/strict posture a server with a critical finding is
          quarantined (tools withheld).
        </p>
      </div>

      {/* Connected servers */}
      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="flex items-center justify-between mb-2">
          <div className="text-sm font-semibold text-text flex items-center gap-2">
            <Server size={16} /> Connected servers
          </div>
          <div className="flex items-center gap-2">
            {upstreams.length > 0 && (
              <button onClick={doRescan} disabled={rescanning}
                className="px-2.5 py-1 rounded-md text-[11px] font-bold border border-border-strong text-text hover:bg-surface-2 transition-colors disabled:opacity-40 flex items-center gap-1">
                {rescanning ? <RefreshCw size={11} className="animate-spin" /> : <ShieldCheck size={11} />}
                RE-SCAN NOW
              </button>
            )}
            <button onClick={refresh} className="text-dim hover:text-text transition-colors"><RefreshCw size={14} /></button>
          </div>
        </div>
        <p className="text-[11px] text-dim mb-2">
          Servers are automatically re-scanned on a timer to catch rug-pulls (silent tool-definition
          changes after connect). A changed server is flagged and quarantined.
        </p>
        {rescanMsg && <div className="text-[11px] mb-2" style={{ color: 'var(--muted)' }}>{rescanMsg}</div>}
        {upstreams.length === 0
          ? <div className="text-sm text-dim py-4 text-center">No servers connected. Connect one above.</div>
          : <div>{upstreams.map(u => <UpstreamRow key={u.id} up={u} onDisconnect={disconnect} />)}</div>}
      </div>

      {/* Tool assignments & tiers */}
      <AssignmentMatrix />

      {/* Connected agents */}
      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="text-sm font-semibold text-text flex items-center gap-2 mb-2">
          <Users size={16} /> Connected agents
          <span className="text-xs text-dim font-normal">(recent handshakes)</span>
        </div>
        {sessions.length === 0
          ? <div className="text-sm text-dim py-4 text-center flex items-center justify-center gap-2">
              <Radio size={14} /> No agent has connected yet. Point Claude Code / Cursor at
              <span className="font-mono">http://127.0.0.1:8010/mcp</span>.
            </div>
          : <div className="flex flex-col gap-1 font-mono text-xs max-h-56 overflow-y-auto">
              {sessions.slice().reverse().map((s, i) => (
                <div key={i} className="flex items-center gap-3 py-1 border-b border-border last:border-b-0">
                  <span className="text-text">{s.client}</span>
                  <span className="text-dim">{s.version}</span>
                  <span className="text-muted">tier {s.tier}</span>
                  {s.count && s.count > 1 && <span className="text-dim">×{s.count}</span>}
                  <span className="text-dim ml-auto">{new Date((s.last_seen ?? s.ts) * 1000).toLocaleTimeString()}</span>
                </div>
              ))}
            </div>}
      </div>
    </div>
  );
}
