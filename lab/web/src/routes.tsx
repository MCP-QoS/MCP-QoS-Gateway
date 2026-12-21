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

const page = (C: React.LazyExoticComponent<any>) => (
  <Suspense fallback={<Loader />}><C /></Suspense>
)

export const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { path: '/',            element: page(Dashboard) },
      { path: '/twin',        element: page(DigitalTwin) },
      { path: '/experiments', element: page(Experiments) },
      { path: '/sandbox',     element: page(Sandbox) },
      { path: '/workflow',    element: page(WorkflowStudio) },
      { path: '/gateway',     element: page(Gateway) },
      { path: '/security',    element: page(Security) },
      { path: '/traces',      element: page(TraceExplorer) },
      { path: '/metrics',     element: page(Metrics) },
      { path: '/compare',     element: page(Compare) },
      { path: '/notebook',    element: page(Notebook) },
      { path: '/figures',     element: page(Figures) },
      { path: '/replay',      element: page(Replay) },
      { path: '/settings',    element: page(Settings) },
    ],
  },
])
