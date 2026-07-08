import React, { useEffect } from 'react'
import { Outlet } from 'react-router-dom'
import { NavRail } from './NavRail'
import { TopBar } from './TopBar'
import { connectTelemetry } from '../../services/ws'

export function AppShell() {
  useEffect(() => {
    connectTelemetry()
  }, [])

  return (
    <div className="flex h-full w-full overflow-hidden" style={{ background: 'var(--bg)' }}>
      <NavRail />
      <div className="flex flex-col flex-1 min-w-0">
        <TopBar />
        <main className="flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
