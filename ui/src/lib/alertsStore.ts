// Shared SLO & Alerts store so Dashboard, Shell badge, and Alerts page always render consistent health state.
import { useSyncExternalStore } from 'react'
import { AlertsSnapshot, api } from './api'

interface AlertsStoreState {
  data: AlertsSnapshot | null
  error: string | null
  loading: boolean
  updated: number | null
}

let state: AlertsStoreState = { data: null, error: null, loading: true, updated: null }
const listeners = new Set<() => void>()
const emit = () => listeners.forEach(l => l())

let timer: number | undefined
let inflight: Promise<void> | null = null

export async function refreshAlerts(): Promise<void> {
  if (inflight) return inflight
  inflight = (async () => {
    try {
      const snap = await api.alerts()
      state = { data: snap, error: null, loading: false, updated: Date.now() }
    } catch (e) {
      state = { ...state, error: e instanceof Error ? e.message : String(e), loading: false }
    } finally {
      inflight = null
      emit()
    }
  })()
  return inflight
}

export function startAlertsPolling(intervalMs: number, live: boolean) {
  if (timer) window.clearInterval(timer)
  refreshAlerts()
  if (!live) return
  timer = window.setInterval(() => {
    if (document.visibilityState === 'visible') refreshAlerts()
  }, Math.max(3000, intervalMs))
}

export function useAlerts(): AlertsStoreState {
  return useSyncExternalStore(cb => { listeners.add(cb); return () => listeners.delete(cb) }, () => state)
}

export interface UnifiedHealth {
  label: string
  tone: 'ok' | 'warn' | 'err' | undefined
  detail: string
}

/** Single canonical health calculation used by both Dashboard and Alerts pages. */
export function computeSystemHealth(snap: AlertsSnapshot | null): UnifiedHealth {
  if (!snap) return { label: '—', tone: undefined, detail: 'evaluating alerts' }
  const sloOk = snap.slo?.compliant !== false
  if (snap.firing_count > 0 && !sloOk) {
    return {
      label: 'Breached',
      tone: 'err',
      detail: `${snap.firing_count} firing · SLO exceeded`,
    }
  }
  if (!sloOk) {
    return {
      label: 'Breached',
      tone: 'err',
      detail: snap.acknowledged_count ? `${snap.acknowledged_count} acknowledged · SLO exceeded` : 'SLO target exceeded',
    }
  }
  if (snap.firing_count > 0) {
    return {
      label: `${snap.firing_count} firing`,
      tone: 'err',
      detail: `${snap.firing_count} active incident${snap.firing_count === 1 ? '' : 's'}`,
    }
  }
  if (snap.acknowledged_count > 0) {
    return {
      label: 'Acknowledged',
      tone: 'warn',
      detail: `${snap.acknowledged_count} acknowledged incident${snap.acknowledged_count === 1 ? '' : 's'}`,
    }
  }
  return {
    label: 'Healthy',
    tone: 'ok',
    detail: snap.slo ? `${snap.slo.samples} calls in ${Math.round(snap.slo.window_s)} s` : 'all rules within target',
  }
}
