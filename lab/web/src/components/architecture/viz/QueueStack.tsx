import React from 'react'

interface QueueStackProps {
  waiting: number
  maxVisible?: number
}

export function QueueStack({ waiting, maxVisible = 8 }: QueueStackProps) {
  const count = Math.min(waiting, maxVisible)
  return (
    <div className="flex gap-0.5 flex-wrap mt-1">
      {Array.from({ length: count }).map((_, i) => (
        <span
          key={i}
          className="w-2 h-2 rounded-sm"
          style={{ background: 'var(--warn)', opacity: 0.7 + i * 0.03 }}
        />
      ))}
      {waiting > maxVisible && (
        <span className="text-[9px]" style={{ color: 'var(--warn)' }}>+{waiting - maxVisible}</span>
      )}
    </div>
  )
}
