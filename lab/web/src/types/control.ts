export type Tier = 'interactive' | 'batch' | 'background';
export type BackendId = 'postgres' | 'external_api' | 'fs' | string;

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
  estimates?: unknown;
  proposal?: unknown;
}
