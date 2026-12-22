import React from 'react'

// No Lab settings are implemented yet, so this page shows no controls (an inert control would
// suggest a setting that does nothing). Gateway settings come from the environment.
export function Settings() {
  return (
    <div className="p-6" style={{ color: 'var(--ink)' }}>
      <h1 className="text-lg font-semibold">Settings</h1>
      <p className="mt-2 text-sm" style={{ color: 'var(--muted)' }}>
        The Research Lab has no settings of its own yet. The gateway is configured through
        environment variables and command-line options; run <code className="font-mono">mcp-qos config</code> to
        see the effective values, and <code className="font-mono">mcp-qos serve --help</code> for the options.
      </p>
    </div>
  )
}
