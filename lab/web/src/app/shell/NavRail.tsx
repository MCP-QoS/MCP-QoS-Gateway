import React from 'react'
import { NavLink } from 'react-router-dom'
import { cn } from '../../lib/utils'
import {
  LayoutDashboard, Network, FlaskConical, BarChart3,
  GitCompare, BookOpen, ImageIcon, Play, Settings,
  Activity, Box, Workflow, ShieldCheck, Server
} from 'lucide-react'

const navSections = [
  {
    title: 'Operate',
    boundary: 'research' as const,
    items: [
      { to: '/',           icon: LayoutDashboard, label: 'Dashboard' },
      { to: '/twin',       icon: Network,         label: 'Digital Twin' },
      { to: '/workflow',   icon: Workflow,        label: 'Workflow Studio' },
      { to: '/experiments',icon: FlaskConical,    label: 'Experiments' },
      { to: '/sandbox',    icon: Box,             label: 'Sandbox' },
      { to: '/replay',     icon: Play,            label: 'Replay' },
    ],
  },
  {
    title: 'Secure',
    boundary: 'product' as const,
    items: [
      { to: '/gateway',    icon: Server,          label: 'Gateway' },
      { to: '/security',   icon: ShieldCheck,     label: 'Security' },
    ],
  },
  {
    title: 'Analyze',
    boundary: 'research' as const,
    items: [
      { to: '/traces',     icon: Activity,        label: 'Traces' },
      { to: '/metrics',    icon: BarChart3,       label: 'Metrics' },
      { to: '/compare',    icon: GitCompare,      label: 'Compare' },
    ],
  },
  {
    title: 'Records',
    boundary: 'research' as const,
    items: [
      { to: '/notebook',   icon: BookOpen,        label: 'Notebook' },
      { to: '/figures',    icon: ImageIcon,       label: 'Results' },
    ],
  },
]

function NavItem({ to, icon: Icon, label }: { to: string; icon: typeof LayoutDashboard; label: string }) {
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) => cn(
        'flex items-center gap-3 px-3 py-2 rounded-lg transition-colors text-sm font-medium whitespace-nowrap border',
        isActive ? '' : 'border-transparent hover:bg-white/[0.04]'
      )}
      style={({ isActive }) =>
        isActive
          ? { background: 'var(--surface-2)', color: 'var(--text)', borderColor: 'var(--border)' }
          : { color: 'var(--text-muted)' }
      }
    >
      <Icon size={18} className="shrink-0" />
      <span className="overflow-hidden">{label}</span>
    </NavLink>
  )
}

export function NavRail() {
  const [version, setVersion] = React.useState<string | null>(null)
  const [researchEnabled, setResearchEnabled] = React.useState(true)
  React.useEffect(() => {
    fetch('/api/version').then(r => (r.ok ? r.json() : null))
      .then(d => setVersion(d?.version ?? null)).catch(() => setVersion(null))
    fetch('/api/boundaries').then(r => (r.ok ? r.json() : null))
      .then(d => { if (typeof d?.research_enabled === 'boolean') setResearchEnabled(d.research_enabled) })
      .catch(() => {})
  }, [])
  const visibleSections = navSections.filter(s => researchEnabled || s.boundary === 'product')
  return (
    <nav
      className="flex flex-col h-full border-r shrink-0 overflow-hidden"
      style={{
        width: 224,
        background: 'var(--surface)',
        borderColor: 'var(--border)',
      }}
    >
      {/* Logo */}
      <div
        className="flex items-center gap-2.5 px-4 shrink-0"
        style={{ minHeight: 64 }}
      >
        <img
          src="/logo.png"
          alt="MCP-QoS"
          className="w-7 h-7 rounded-lg shrink-0 object-cover"
        />
        <span className="text-base font-semibold tracking-tight" style={{ color: 'var(--text)' }}>MCP-QoS</span>
      </div>

      {/* Nav sections */}
      <div className="flex-1 px-2.5 pb-2 overflow-y-auto overflow-x-hidden">
        {visibleSections.map(section => (
          <div key={section.title} className="mb-1.5">
            <div
              className="px-2 pt-4 pb-1.5 text-[11px] font-semibold uppercase tracking-wider"
              style={{ color: 'var(--text-dim)' }}
            >
              {section.title}
            </div>
            <div className="flex flex-col gap-0.5">
              {section.items.map(item => <NavItem key={item.to} {...item} />)}
            </div>
          </div>
        ))}
      </div>

      {/* Footer: settings + version */}
      <div className="px-2.5 py-3 border-t shrink-0" style={{ borderColor: 'var(--border)' }}>
        <NavItem to="/settings" icon={Settings} label="Settings" />
        <div
          className="px-2 pt-3 text-[11px] whitespace-nowrap overflow-hidden"
          style={{ color: 'var(--text-dim)' }}
        >
          {version ? `v${version}` : 'version unknown'} · Research Lab
        </div>
      </div>
    </nav>
  )
}
