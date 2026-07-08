import React from 'react'
import { tierColors } from '../../../theme/tiers'

export function Legend() {
  return (
    <div
      className="absolute bottom-3 left-3 flex items-center gap-4 px-3 py-2 rounded-lg z-10 text-[10px]"
      style={{
        background: 'var(--glass)',
        backdropFilter: 'blur(8px)',
        border: '1px solid var(--line2)',
      }}
    >
      {(Object.entries(tierColors) as [string, string][]).map(([tier, color]) => (
        <span key={tier} className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full" style={{ background: color }} />
          <span style={{ color: 'var(--muted)' }}>{tier}</span>
        </span>
      ))}
      <span className="flex items-center gap-1.5">
        <span className="w-2.5 h-2.5 rounded-full" style={{ background: 'var(--accent)' }} />
        <span style={{ color: 'var(--muted)' }}>ctrl</span>
      </span>
    </div>
  )
}
