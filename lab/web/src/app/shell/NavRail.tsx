import React from 'react'
import { NavLink } from 'react-router-dom'
import { cn } from '../../lib/utils'
import {
  LayoutDashboard, Network, FlaskConical, BarChart3,
  GitCompare, BookOpen, ImageIcon, Play, Settings,
  Activity, Box
} from 'lucide-react'

const navItems = [
  { to: '/',            icon: LayoutDashboard, label: 'Dashboard' },
  { to: '/twin',        icon: Network,          label: 'Digital Twin' },
  { to: '/experiments', icon: FlaskConical,     label: 'Experiments' },
  { to: '/sandbox',     icon: Box,              label: 'Sandbox' },
  { to: '/traces',      icon: Activity,         label: 'Traces' },
  { to: '/metrics',     icon: BarChart3,        label: 'Metrics' },
  { to: '/compare',     icon: GitCompare,       label: 'Compare' },
  { to: '/notebook',    icon: BookOpen,         label: 'Notebook' },
  { to: '/figures',     icon: ImageIcon,        label: 'Figures' },
  { to: '/replay',      icon: Play,             label: 'Replay' },
  { to: '/settings',    icon: Settings,         label: 'Settings' },
]

export function NavRail() {
  return (
    <nav
      className="flex flex-col h-full border-r shrink-0 overflow-hidden"
      style={{
        width: 188,
        background: 'var(--panel)',
        borderColor: 'var(--line)',
      }}
    >
      {/* Logo */}
      <div
        className="flex items-center gap-3 px-3 py-3 border-b shrink-0"
        style={{ borderColor: 'var(--line)', minHeight: 48 }}
      >
        <img
          src="/logo.png"
          alt="MCP-QoS"
          className="w-8 h-8 rounded-lg shrink-0 object-cover"
          style={{ boxShadow: '0 0 10px rgba(78,227,155,0.3)' }}
        />
        <div className="flex flex-col overflow-hidden whitespace-nowrap">
          <span className="text-xs font-bold leading-tight" style={{ color: 'var(--int)' }}>MCP-QoS</span>
          <span className="text-[10px] leading-tight" style={{ color: 'var(--dim)' }}>Research Lab</span>
        </div>
      </div>

      {/* Nav items */}
      <div className="flex-1 py-2 overflow-y-auto overflow-x-hidden">
        {navItems.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) => cn(
              'flex items-center gap-3 px-3.5 py-2.5 mx-1.5 my-0.5 rounded-md transition-colors text-xs font-medium whitespace-nowrap',
              isActive ? '' : 'hover:bg-white/5'
            )}
            style={({ isActive }) =>
              isActive
                ? { background: 'var(--int)', color: '#000' }
                : { color: 'var(--muted)' }
            }
          >
            <Icon size={15} className="shrink-0" />
            <span className="overflow-hidden">{label}</span>
          </NavLink>
        ))}
      </div>

      {/* Footer version */}
      <div
        className="px-3.5 py-2.5 border-t whitespace-nowrap overflow-hidden"
        style={{ borderColor: 'var(--line)', color: 'var(--dim)', fontSize: 10 }}
      >
        v0.4.0 · G6 PASS
      </div>
    </nav>
  )
}
