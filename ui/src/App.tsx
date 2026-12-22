import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { Toasts } from './components/ui'
import { startAlertsPolling } from './lib/alertsStore'
import { startHistory } from './lib/history'
import { usePrefs } from './lib/settings'
import { Dashboard } from './pages/Dashboard'
import { Servers } from './pages/Servers'
import { ConnectClients } from './pages/ConnectClients'
import { ToolExplorer } from './pages/ToolExplorer'
import { Agents } from './pages/Agents'
import { Admission } from './pages/Admission'
import { Security } from './pages/Security'
import { Traces } from './pages/Traces'
import { Metrics } from './pages/Metrics'
import { Alerts } from './pages/Alerts'
import { Settings } from './pages/Settings'
import { Diagnostics } from './pages/Diagnostics'

export function App() {
  const prefs = usePrefs()
  useEffect(() => {
    startHistory(prefs.intervalMs, prefs.live, prefs.historyMin)
    startAlertsPolling(prefs.intervalMs, prefs.live)
  }, [prefs.intervalMs, prefs.live, prefs.historyMin])
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/servers" element={<Servers />} />
        <Route path="/connect" element={<ConnectClients />} />
        <Route path="/tools" element={<ToolExplorer />} />
        <Route path="/agents" element={<Agents />} />
        <Route path="/admission" element={<Admission />} />
        <Route path="/security" element={<Security />} />
        <Route path="/traces" element={<Traces />} />
        <Route path="/metrics" element={<Metrics />} />
        <Route path="/alerts" element={<Alerts />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/diagnostics" element={<Diagnostics />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <Toasts />
    </Shell>
  )
}
