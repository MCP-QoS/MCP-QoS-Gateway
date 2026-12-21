import { Tier, BackendId, ControllerDecision } from './control';

export interface Gate {
  capacity: number;
  in_flight: number;
  waiting: number;
}

export interface TierStat {
  n: number;
  rate_rps: number;
  ok_frac: number;
  mean_ms: number;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number;
  mean_queue_ms: number;
}

export interface BackendStat {
  n: number;
  rate_rps: number;
  mean_server_ms: number;
  p10_server_ms: number;
  min_server_ms: number;
  mean_exec_ms: number;
  mean_queue_ms: number;
}

export interface ControlState {
  config: {
    qos_enabled: boolean;
    weights: Record<Tier, number>;
    gates: Record<BackendId, Gate>;
  };
  per_tier: Record<Tier, TierStat>;
  per_backend: Record<BackendId, BackendStat>;
  mix: Record<Tier, Record<BackendId, number>>;
  window_s: number;
}

export interface StubHealth {
  status: string;
  // extend based on python stub
}

export interface ServerHealth {
  status: string;
  // extend based on python server
}

export interface Frame {
  ts: number;
  stack: Record<'stub' | 'server' | 'proxy' | 'controller' | 'load', boolean>;
  state: ControlState | null;
  stub: StubHealth | null;
  server: ServerHealth | null;
  controller: ControllerDecision | null;
}
