import React from 'react'
import { useStackStatus } from '../../store/selectors'
import { useSessionStore } from '../../store/sessionStore'
import { api } from '../../services/api'

const stackKeys = ['stub', 'server', 'proxy', 'controller', 'load'] as const

const statusColor = (up: boolean | undefined) => up ? 'var(--interactive)' : 'var(--border-strong)'

export function TopBar() {
  const stack = useStackStatus()
  const { stackRunning, loadRunning, setStackRunning, setLoadRunning } = useSessionStore()

  const handleStackToggle = async () => {
    try {
      if (stackRunning) {
        await api.stack.stop()
        setStackRunning(false)
      } else {
        await api.stack.start(false, 8)
        setStackRunning(true)
      }
    } catch (e) { console.error(e) }
  }

  return (
    <header
      className="flex items-center gap-4 px-4 h-10 border-b shrink-0 text-xs z-10"
      style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
    >
      {/* Stack status pills */}
      <div className="flex items-center gap-2">
        {stackKeys.map(key => (
          <span
            key={key}
            className="flex items-center gap-1.5 px-2 py-0.5 rounded-full font-medium"
            style={{
              background: stack?.[key] ? 'rgb(var(--interactive-rgb) / 0.12)' : 'rgb(var(--text-rgb) / 0.05)',
              color: stack?.[key] ? 'var(--interactive)' : 'var(--text-dim)',
              border: `1px solid ${stack?.[key] ? 'rgb(var(--interactive-rgb) / 0.3)' : 'var(--border)'}`,
            }}
          >
            <span
              className="w-1.5 h-1.5 rounded-full"
              style={{ background: statusColor(stack?.[key]) }}
            />
            {key}
          </span>
        ))}
      </div>

      <div className="flex-1" />

      {/* Live indicator */}
      <span
        className="flex items-center gap-1.5 text-[11px] font-semibold"
        style={{ color: stack ? 'var(--interactive)' : 'var(--text-dim)' }}
      >
        <span
          className="w-1.5 h-1.5 rounded-full"
          style={{
            background: stack ? 'var(--interactive)' : 'var(--border-strong)',
            boxShadow: stack ? '0 0 6px var(--interactive)' : 'none',
          }}
        />
        {stack ? 'live' : 'connecting…'}
      </span>
    </header>
  )
}
