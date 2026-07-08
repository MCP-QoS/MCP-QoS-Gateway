import { create } from 'zustand';
import { Frame, ControllerDecision, Tier, BackendId } from '../types';

export interface TelemetryState {
  latestFrame: Frame | null;
  history: {
    interactiveP99: { ts: number; val: number }[];
    throughput: { ts: number; val: number }[];
    controllerDecisions: { ts: number; decision: ControllerDecision }[];
  };
  setFrame: (frame: Frame) => void;
}

const MAX_HISTORY = 1000;

export const useTelemetryStore = create<TelemetryState>((set) => ({
  latestFrame: null,
  history: {
    interactiveP99: [],
    throughput: [],
    controllerDecisions: [],
  },
  setFrame: (frame) => set((state) => {
    const interactiveP99 = frame.state?.per_tier['interactive']?.p99_ms || 0;
    const throughput = Object.values(frame.state?.per_tier || {}).reduce((acc, stat) => acc + stat.rate_rps, 0);

    const newHistory = { ...state.history };
    newHistory.interactiveP99 = [...newHistory.interactiveP99, { ts: frame.ts, val: interactiveP99 }].slice(-MAX_HISTORY);
    newHistory.throughput = [...newHistory.throughput, { ts: frame.ts, val: throughput }].slice(-MAX_HISTORY);
    
    if (frame.controller) {
      newHistory.controllerDecisions = [...newHistory.controllerDecisions, { ts: frame.ts, decision: frame.controller }].slice(-MAX_HISTORY);
    }

    return {
      latestFrame: frame,
      history: newHistory,
    };
  }),
}));
