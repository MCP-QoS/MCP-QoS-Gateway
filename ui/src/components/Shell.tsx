import { ReactNode, useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  Activity, BarChart3, Bell, Gauge as GaugeIcon, LayoutDashboard, Menu, Monitor, Moon,
  PanelLeftClose, PanelLeftOpen, Pause, Play, PlugZap, RefreshCw, Server,
  Settings as SettingsIcon, ShieldCheck, Stethoscope, Sun, Users, WifiOff, Wrench,
} from 'lucide-react'
import { refreshAlerts, useAlerts } from '../lib/alertsStore'
import { api } from '../lib/api'
import { GatewayContext } from '../lib/gateway'
import { refreshHistory } from '../lib/history'
import { usePoll } from '../lib/poll'
import { setPrefs, ThemePref, usePrefs } from '../lib/settings'
import { BrandLogo, Pill } from './ui'

export const NAV = [
  { group: 'Operate', items: [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, desc: 'Gateway health, traffic and admission at a glance' },
    { to: '/servers', label: 'Connected Servers', icon: Server, desc: 'MCP servers behind the gateway and their tools' },
    { to: '/connect', label: 'Connect Clients', icon: PlugZap, desc: 'Connect Claude, Cursor, Codex or custom MCP agents' },
    { to: '/tools', label: 'Tool Explorer', icon: Wrench, desc: 'Browse schemas, backend policies and test tool calls' },
    { to: '/agents', label: 'Agents & Tiers', icon: Users, desc: 'Verified identities, sessions and priority tiers' },
    { to: '/admission', label: 'Admission Control', icon: GaugeIcon, desc: 'Concurrency caps, fair queues and online controller' },
  ] },
  { group: 'Security', items: [
    { to: '/security', label: 'Security & Trust', icon: ShieldCheck, desc: 'Server scorecards and per-call trust decisions' },
  ] },
  { group: 'Observe', items: [
    { to: '/traces', label: 'Live Traces', icon: Activity, desc: 'Every tool call as it passes the gateway' },
    { to: '/metrics', label: 'Metrics', icon: BarChart3, desc: 'Latency, throughput and queueing over time' },
    { to: '/alerts', label: 'Alerts', icon: Bell, desc: 'SLOs, backend saturation, disconnects and drift alerts' },
  ] },
  { group: 'Configure', items: [
    { to: '/settings', label: 'Settings', icon: SettingsIcon, desc: 'Console preferences, observability and gateway switches' },
    { to: '/diagnostics', label: 'Diagnostics', icon: Stethoscope, desc: 'Version, capabilities and connectivity checks' },
  ] },
]

const THEMES: { v: ThemePref; icon: typeof Sun; label: string }[] = [
  { v: 'light', icon: Sun, label: 'Light' },
  { v: 'dark', icon: Moon, label: 'Dark' },
  { v: 'system', icon: Monitor, label: 'System' },
]

export function Shell({ children }: { children: ReactNode }) {
  const prefs = usePrefs()
  const loc = useLocation()
  const [open, setOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem('mcpqos.sidebarCollapsed') === '1' } catch { return false }
  })
  const health = usePoll(() => api.health(), [], { intervalMs: 5000 })
  const diag = usePoll(() => api.diagnostics(), [], { intervalMs: 30000 })
  const alerts = useAlerts()
  const current = NAV.flatMap(g => g.items).find(i => i.to === loc.pathname) ?? NAV[0].items[0]

  useEffect(() => { setOpen(false) }, [loc.pathname])
  useEffect(() => { document.title = `${current.label} · MCP-QoS` }, [current.label])

  const toggleCollapse = () => {
    setCollapsed(v => {
      const next = !v
      try { localStorage.setItem('mcpqos.sidebarCollapsed', next ? '1' : '0') } catch { /* ignore */ }
      return next
    })
  }

  const up = !!health.data && !health.error
  const offline = !health.loading && !up
  const theme = THEMES.find(t => t.v === prefs.theme) ?? THEMES[2]
  const nextTheme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]
  const retryAll = () => { health.refresh(); diag.refresh(); refreshHistory(); refreshAlerts() }

  return (
    <GatewayContext.Provider value={{
      online: up,
      loading: health.loading,
      error: health.error,
      health: health.data,
      version: diag.data?.version ?? null,
      lastUpdated: health.updated,
      retry: retryAll,
    }}>
      <div className={`app ${collapsed ? 'collapsed' : ''}`}>
        {open && <div className="sidebar-scrim" onClick={() => setOpen(false)} />}
        <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Main navigation">
          <div className="brand">
            <NavLink to="/" className="brand-link" title="MCP-QoS Dashboard">
              <BrandLogo size={26} />
              <div className="brand-text">
                <strong>MCP-QoS</strong>
                <small>Gateway console</small>
              </div>
            </NavLink>
            <button type="button" className="btn ghost icon sm collapse-btn"
                    aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                    title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                    onClick={toggleCollapse}>
              {collapsed ? <PanelLeftOpen size={15} /> : <PanelLeftClose size={15} />}
            </button>
          </div>
          <nav>
            {NAV.map(g => (
              <div className="nav-group" key={g.group}>
                <div className="nav-label">{g.group}</div>
                {g.items.map(i => (
                  <NavLink key={i.to} to={i.to} end className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={i.label}>
                    <i.icon size={15} strokeWidth={1.8} />
                    <span className="nav-text">{i.label}</span>
                    {i.to === '/alerts' && (alerts.data?.firing_count ?? 0) > 0 && (
                      <Pill tone="err">{alerts.data!.firing_count}</Pill>
                    )}
                  </NavLink>
                ))}
              </div>
            ))}
          </nav>
          <div className="sidebar-foot">
            <div className="row" style={{ gap: 7 }} title={up ? 'Gateway reachable' : health.error ?? 'Checking'}>
              <span className="dot" style={{ color: up ? 'var(--ok)' : health.loading ? 'var(--text-dim)' : 'var(--err)' }} />
              <span className="label">{up ? 'Gateway online' : health.loading ? 'Connecting…' : 'Gateway offline'}</span>
            </div>
            <div className="sidebar-meta">
              <span className="mono">{diag.data?.version ? `v${diag.data.version}` : 'gateway'}</span>
              {up && <span>{health.data!.qos_enabled ? 'QoS on' : 'QoS off'}</span>}
            </div>
          </div>
        </aside>

        <div className="main">
          <header className="topbar">
            <button type="button" className="btn ghost icon menu-btn" aria-label="Open navigation" onClick={() => setOpen(true)}><Menu size={18} /></button>
            <div className="topbar-title">
              <h1>{current.label}</h1>
              <span className="desc">{current.desc}</span>
            </div>
            <div className="topbar-actions">
              {up ? (health.data!.qos_enabled ? <Pill tone="ok" dot>QoS on</Pill> : <Pill tone="warn" dot>QoS off</Pill>)
                : offline ? <Pill tone="err" dot>Offline</Pill> : null}
              <div className="segmented hide-sm" role="group" aria-label="Refresh">
                <button type="button" aria-pressed={prefs.live} onClick={() => setPrefs({ live: !prefs.live })} title={prefs.live ? 'Pause live updates' : 'Resume live updates'}>
                  {prefs.live ? <><Pause size={12} />Live</> : <><Play size={12} />Paused</>}
                </button>
              </div>
              <select id="topbar-interval" name="intervalMs" className="select sm hide-sm" aria-label="Refresh interval" value={prefs.intervalMs} onChange={e => setPrefs({ intervalMs: Number(e.target.value) })}>
                {[1000, 2000, 5000, 10000].map(v => <option key={v} value={v}>every {v / 1000} s</option>)}
              </select>
              <button type="button" className="btn ghost icon" aria-label={`Theme: ${theme.label}. Switch to ${nextTheme.label}`} title={`Theme: ${theme.label} (click for ${nextTheme.label})`}
                      onClick={() => setPrefs({ theme: nextTheme.v })}>
                <theme.icon size={16} />
              </button>
            </div>
          </header>

          {offline && (
            <div className="global-offline" role="alert">
              <div className="global-offline-main">
                <WifiOff size={17} />
                <div>
                  <div style={{ fontWeight: 600 }}>Gateway is disconnected</div>
                  <div className="muted" style={{ fontSize: 12 }}>
                    Cannot reach <code>/healthz</code> on this host. Start the gateway with <code>mcp-qos serve</code> (or check the port/proxy) and retry.
                  </div>
                </div>
              </div>
              <button type="button" className="btn sm" onClick={retryAll}><RefreshCw size={13} />Retry connection</button>
            </div>
          )}

          <main className="content">{children}</main>
        </div>
      </div>
    </GatewayContext.Provider>
  )
}
