// Console preferences, stored in this browser only (localStorage).
import { useSyncExternalStore } from 'react'

export type ThemePref = 'system' | 'light' | 'dark'
export interface Prefs { theme: ThemePref; intervalMs: number; live: boolean; historyMin: number }

const KEY = 'mcpqos.prefs'
const DEFAULTS: Prefs = { theme: 'system', intervalMs: 2000, live: true, historyMin: 30 }

function load(): Prefs {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    const theme = localStorage.getItem('mcpqos.theme') as ThemePref | null
    return { ...DEFAULTS, ...raw, ...(theme ? { theme } : {}) }
  } catch { return DEFAULTS }
}

let prefs = load()
const listeners = new Set<() => void>()

export function applyTheme(t: ThemePref = prefs.theme) {
  const dark = t === 'dark' || (t === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

export function setPrefs(patch: Partial<Prefs>) {
  prefs = { ...prefs, ...patch }
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs))
    localStorage.setItem('mcpqos.theme', prefs.theme)   // read by index.html before first paint
  } catch { /* storage unavailable */ }
  if (patch.theme) applyTheme(prefs.theme)
  listeners.forEach(l => l())
}

export function usePrefs(): Prefs {
  return useSyncExternalStore(cb => { listeners.add(cb); return () => listeners.delete(cb) }, () => prefs)
}

window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
  if (prefs.theme === 'system') applyTheme('system')
})
