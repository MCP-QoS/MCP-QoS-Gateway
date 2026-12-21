import { useCallback, useEffect, useRef, useState } from 'react'
import { usePrefs } from './settings'

export interface Polled<T> { data: T | null; error: string | null; loading: boolean; updated: number | null; refresh: () => void }

/** Fetch now and then every refresh interval while Live is on (and the tab is visible). */
export function usePoll<T>(fn: () => Promise<T>, deps: unknown[] = [], opts: { intervalMs?: number; live?: boolean } = {}): Polled<T> {
  const prefs = usePrefs()
  const interval = opts.intervalMs ?? prefs.intervalMs
  const live = opts.live ?? prefs.live
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [updated, setUpdated] = useState<number | null>(null)
  const fnRef = useRef(fn)
  fnRef.current = fn

  const run = useCallback(async () => {
    try {
      const d = await fnRef.current()
      setData(d); setError(null); setUpdated(Date.now())
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally { setLoading(false) }
  }, [])

  useEffect(() => {
    run()
    if (!live) return
    const id = window.setInterval(() => { if (document.visibilityState === 'visible') run() }, interval)
    return () => window.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run, interval, live, ...deps])

  return { data, error, loading, updated, refresh: run }
}
