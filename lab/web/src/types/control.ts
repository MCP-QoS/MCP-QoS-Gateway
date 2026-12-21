export type Tier = 'interactive' | 'batch' | 'background';
export type BackendId = 'postgres' | 'external_api' | 'fs' | string;

// Per-tier estimate the controller measures each interval (control/estimator snapshot).
export interface TierEstimate {
  rate_rps: number;
  demand_rps: number;
  mean_ms: number;
  p99_ms: number;
  mean_queue_ms: number;
  tail_ratio: number;
  ok_frac: number;
}

// Per-backend estimate incl. identified concurrency (capacity_est) and saturation.
export interface BackendEstimate {
  rate_rps: number;
  service_ms: number;
  mean_server_ms: number;
  mean_queue_ms: number;
  population: number;
  saturated: boolean;
  cap_seen: number;
  capacity_est: number | null;
}

export interface ControllerEstimates {
  tiers: Record<Tier, TierEstimate>;
  backends: Record<BackendId, BackendEstimate>;
}

// Model prediction for a candidate config: mean/p99 latency + SLO attainment β∈[0,1].
export interface TierPrediction {
  mean_ms: number;
  p99_ms: number;
  beta: number;
}

// The optimizer's proposed config and its predicted objective/outcome.
export interface ControllerProposal {
  qos: boolean;
  weights: Record<Tier, number>;
  caps: Record<BackendId, number>;
  objective: number;
  predicted?: Record<Tier, TierPrediction>;
}

export interface ControllerDecision {
  ts: number;
  applied?: {
    qos_enabled: boolean;
    weights: Record<Tier, number>;
    caps: Record<BackendId, number>;
  };
  probe?: Record<BackendId, { phase: string; cap: number }>;
  capacity_shift?: BackendId[];
  regime_change?: boolean;
  identifying?: boolean;
  placement_changed?: boolean;
  idle?: boolean;
  error?: string;
  incumbent_objective?: number;
  estimates?: ControllerEstimates;
  proposal?: ControllerProposal;
}
