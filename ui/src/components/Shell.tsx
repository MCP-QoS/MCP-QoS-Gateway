import { ReactNode, useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  Activity, BarChart3, Gauge as GaugeIcon, LayoutDashboard, Menu, Monitor, Moon, Pause, Play,
  Server, Settings as SettingsIcon, ShieldCheck, Stethoscope, Sun, Users,
} from 'lucide-react'
import { api } from '../lib/api'
import { usePoll } from '../lib/poll'
import { setPrefs, ThemePref, usePrefs } from '../lib/settings'
import { Pill } from './ui'

export const NAV = [
  { group: 'Operate', items: [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, desc: 'Gateway health, traffic and admission at a glance' },
    { to: '/servers', label: 'Connected Servers', icon: Server, desc: 'MCP servers behind the gateway and their tools' },
    { to: '/agents', label: 'Agents & Tiers', icon: Users, desc: 'Agents seen and the priority tier of each tool call' },
    { to: '/admission', label: 'Admission Control', icon: GaugeIcon, desc: 'Concurrency caps, queues and the controller' },
  ] },
  { group: 'Security', items: [
    { to: '/security', label: 'Security & Trust', icon: ShieldCheck, desc: 'Server scorecards and per-call trust decisions' },
  ] },
  { group: 'Observe', items: [
    { to: '/traces', label: 'Live Traces', icon: Activity, desc: 'Every tool call as it passes the gateway' },
    { to: '/metrics', label: 'Metrics', icon: BarChart3, desc: 'Latency, throughput and queueing over time' },
  ] },
  { group: 'Configure', items: [
    { to: '/settings', label: 'Settings', icon: SettingsIcon, desc: 'Console preferences and gateway switches' },
    { to: '/diagnostics', label: 'Diagnostics', icon: Stethoscope, desc: 'Version, configuration and connectivity checks' },
  ] },
]

const THEMES: { v: ThemePref; icon: typeof Sun; label: string }[] = [
  { v: 'light', icon: Sun, label: 'Light' }, { v: 'dark', icon: Moon, label: 'Dark' }, { v: 'system', icon: Monitor, label: 'System' },
]

export function Shell({ children }: { children: ReactNode }) {
  const prefs = usePrefs()
  const loc = useLocation()
  const [open, setOpen] = useState(false)
  const health = usePoll(() => api.health(), [], { intervalMs: 5000 })
  const current = NAV.flatMap(g => g.items).find(i => i.to === loc.pathname) ?? NAV[0].items[0]
  useEffect(() => { setOpen(false) }, [loc.pathname])
  useEffect(() => { document.title = `${current.label} · MCP-QoS` }, [current.label])
  const up = !!health.data && !health.error
  const theme = THEMES.find(t => t.v === prefs.theme) ?? THEMES[2]
  const nextTheme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]

  return (
    <div className="app">
      {open && <div className="sidebar-scrim" onClick={() => setOpen(false)} />}
      <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Main navigation">
        <div className="brand">
          <div className="brand-mark"><svg width="16" height="16" viewBox="0 0 32 32" aria-hidden><path d="M7 22V10l9 7 9-7v12" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" /></svg></div>
          <span>MCP-QoS<small>Gateway console</small></span>
        </div>
        <nav>
          {NAV.map(g => (
            <div className="nav-group" key={g.group}>
              <div className="nav-label">{g.group}</div>
              {g.items.map(i => (
                <NavLink key={i.to} to={i.to} end className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={i.label}>
                  <i.icon size={17} strokeWidth={1.8} /><span>{i.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span className="row" style={{ gap: 6 }} title={up ? 'Gateway reachable' : health.error ?? 'Checking'}>
            <span className="dot" style={{ color: up ? 'var(--ok)' : health.loading ? 'var(--text-dim)' : 'var(--err)' }} />
            <span className="label">{up ? 'Gateway online' : health.loading ? 'Connecting…' : 'Gateway unreachable'}</span>
          </span>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="btn ghost icon menu-btn" aria-label="Open navigation" onClick={() => setOpen(true)}><Menu size={18} /></button>
          <h1>{current.label}</h1>
          <span className="desc">{current.desc}</span>
          <span className="spacer" />
          {up && (health.data!.qos_enabled ? <Pill tone="ok" dot>QoS on</Pill> : <Pill tone="warn" dot>QoS off</Pill>)}
          <div className="segmented hide-sm" role="group" aria-label="Refresh">
            <button type="button" aria-pressed={prefs.live} onClick={() => setPrefs({ live: !prefs.live })} title={prefs.live ? 'Pause live updates' : 'Resume live updates'}>
              {prefs.live ? <><Pause size={13} />Live</> : <><Play size={13} />Paused</>}
            </button>
          </div>
          <select className="select sm hide-sm" aria-label="Refresh interval" value={prefs.intervalMs} onChange={e => setPrefs({ intervalMs: Number(e.target.value) })}>
            {[1000, 2000, 5000, 10000].map(v => <option key={v} value={v}>every {v / 1000} s</option>)}
          </select>
          <button className="btn ghost icon" aria-label={`Theme: ${theme.label}. Switch to ${nextTheme.label}`} title={`Theme: ${theme.label} (click for ${nextTheme.label})`}
                  onClick={() => setPrefs({ theme: nextTheme.v })}>
            <theme.icon size={17} />
          </button>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  )
}
