import { Tier, BackendId } from './control';

export interface TraceSample {
  ts_ns: number;
  tier: Tier;
  tool: string;
  cost_class: string;
  effect_class: string;
  backend_id: BackendId;
  serialize_ms: number;
  queue_ms: number;
  exec_ms: number;
  server_exec_ms: number;
  parse_ms: number;
  proxy_overhead_ms: number;
  total_ms: number;
  ok: boolean;
}
