import { TelemetryState, useTelemetryStore } from './telemetryStore'
import { Tier, BackendId } from '../types'

// Telemetry Selectors
export const useInteractiveP99 = () =>
  useTelemetryStore((s: TelemetryState) => s.latestFrame?.state?.per_tier['interactive']?.p99_ms ?? 0)

export const useTierStat = (tier: Tier) =>
  useTelemetryStore((s: TelemetryState) => s.latestFrame?.state?.per_tier[tier])

export const useGate = (backend: BackendId) =>
  useTelemetryStore((s: TelemetryState) => s.latestFrame?.state?.config.gates[backend])

export const useStackStatus = () =>
  useTelemetryStore((s: TelemetryState) => s.latestFrame?.stack)

// Series Selectors
export const useInteractiveP99Series = () =>
  useTelemetryStore((s: TelemetryState) => s.history.interactiveP99)

export const useThroughputSeries = () =>
  useTelemetryStore((s: TelemetryState) => s.history.throughput)
