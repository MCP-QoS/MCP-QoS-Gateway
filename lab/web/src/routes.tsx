import React, { lazy, Suspense } from 'react'
import { createBrowserRouter } from 'react-router-dom'
import { AppShell } from './app/shell/AppShell'

const Dashboard    = lazy(() => import('./pages/Dashboard').then(m => ({ default: m.Dashboard })))
const DigitalTwin  = lazy(() => import('./pages/DigitalTwin').then(m => ({ default: m.DigitalTwinPage })))
const Experiments  = lazy(() => import('./pages/Experiments').then(m => ({ default: m.Experiments })))
const Sandbox      = lazy(() => import('./pages/Sandbox').then(m => ({ default: m.Sandbox })))
const WorkflowStudio = lazy(() => import('./pages/WorkflowStudio').then(m => ({ default: m.WorkflowStudio })))
const Security     = lazy(() => import('./pages/Security').then(m => ({ default: m.Security })))
const Gateway      = lazy(() => import('./pages/Gateway').then(m => ({ default: m.Gateway })))
const TraceExplorer = lazy(() => import('./pages/TraceExplorer').then(m => ({ default: m.TraceExplorer })))
const Metrics      = lazy(() => import('./pages/Metrics').then(m => ({ default: m.Metrics })))
const Compare      = lazy(() => import('./pages/Compare').then(m => ({ default: m.Compare })))
const Notebook     = lazy(() => import('./pages/Notebook').then(m => ({ default: m.Notebook })))
const Figures      = lazy(() => import('./pages/Figures').then(m => ({ default: m.Figures })))
const Replay       = lazy(() => import('./pages/Replay').then(m => ({ default: m.Replay })))
const Settings     = lazy(() => import('./pages/Settings').then(m => ({ default: m.Settings })))

const Loader = () => (
  <div className="flex h-full items-center justify-center" style={{ color: 'var(--dim)' }}>
    <div className="text-xs animate-pulse">Loading…</div>
  </div>
)

export const PRODUCT_PATHS = ['/gateway', '/security', '/settings'] as const
export const RESEARCH_PATHS = [
  '/', '/twin', '/experiments', '/sandbox', '/workflow',
  '/traces', '/metrics', '/compare', '/notebook', '/figures', '/replay',
] as const

function ResearchBoundary({ children }: { children: React.ReactNode }) {
  const [enabled, setEnabled] = React.useState<boolean | null>(null)
  React.useEffect(() => {
    fetch('/api/boundaries').then(r => (r.ok ? r.json() : null))
      .then(d => setEnabled(typeof d?.research_enabled === 'boolean' ? d.research_enabled : true))
      .catch(() => setEnabled(true))
  }, [])
  if (enabled === false) {
    return (
      <div className="p-6 text-sm" style={{ color: 'var(--text-muted)' }}>
        <h2 className="text-base font-semibold mb-1" style={{ color: 'var(--text)' }}>Research features disabled</h2>
        <p>This Lab instance is running in product-only boundary mode (<code>MCPQOS_LAB_RESEARCH=0</code>).</p>
      </div>
    )
  }
  return <>{children}</>
}

const page = (C: React.LazyExoticComponent<any>, boundary: 'product' | 'research' = 'research') => {
  const el = <Suspense fallback={<Loader />}><C /></Suspense>
  return boundary === 'research' ? <ResearchBoundary>{el}</ResearchBoundary> : el
}

export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: '/',            element: page(Dashboard, 'research') },
      { path: '/twin',        element: page(DigitalTwin, 'research') },
      { path: '/experiments', element: page(Experiments, 'research') },
      { path: '/sandbox',     element: page(Sandbox, 'research') },
      { path: '/workflow',    element: page(WorkflowStudio, 'research') },
      { path: '/gateway',     element: page(Gateway, 'product') },
      { path: '/security',    element: page(Security, 'product') },
      { path: '/traces',      element: page(TraceExplorer, 'research') },
      { path: '/metrics',     element: page(Metrics, 'research') },
      { path: '/compare',     element: page(Compare, 'research') },
      { path: '/notebook',    element: page(Notebook, 'research') },
      { path: '/figures',     element: page(Figures, 'research') },
      { path: '/replay',      element: page(Replay, 'research') },
      { path: '/settings',    element: page(Settings, 'product') },
    ],
  },
])
