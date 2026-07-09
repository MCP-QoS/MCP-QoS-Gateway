import { getApiBaseUrl } from './backend';
import { Tier, BackendId, TraceSample, ResultSummary } from '../types';

const baseUrl = getApiBaseUrl();

async function post(path: string, body?: any) {
  const response = await fetch(`${baseUrl}${path}`, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`API Error: ${response.statusText}`);
  return response.json();
}

async function get(path: string) {
  const response = await fetch(`${baseUrl}${path}`);
  if (!response.ok) throw new Error(`API Error: ${response.statusText}`);
  return response.json();
}

export const api = {
  stack: {
    start: (qos: boolean, api_concurrency: number) => post('/api/stack/start', { qos, api_concurrency }),
    stop: () => post('/api/stack/stop'),
  },
  load: {
    start: (
      interactive: number,
      batch: number,
      background: number,
      opts?: { duration?: number; seed?: number; pattern?: 'steady' | 'ramp' | 'burst' },
    ) => post('/api/load/start', { interactive, batch, background, ...(opts ?? {}) }),
    stop: () => post('/api/load/stop'),
  },
  controller: {
    start: () => post('/api/controller/start'),
    stop: () => post('/api/controller/stop'),
  },
  control: {
    config: (qos_enabled?: boolean, weights?: Record<Tier, number>, caps?: Record<BackendId, number>) =>
      post('/api/control/config', { qos_enabled, weights, caps }),
  },
  inject: {
    capacity: (value: number) => post('/api/inject/capacity', { value }),
  },
  traces: {
    list: (n: number = 100): Promise<{ traces: TraceSample[] }> => get(`/api/traces?n=${n}`),
  },
  results: {
    list: (): Promise<{ results: ResultSummary[] }> => get('/api/results'),
  },
  figures: {
    list: (): Promise<{ figures: FigureInfo[]; stats_md: string }> => get('/api/figures'),
  },
};

export interface FigureInfo {
  name: string;
  png: string;
  pdf: string | null;
  mtime: number;
}
