import { create } from 'zustand';

export interface ExperimentState {
  activeExperiment: string | null;
  logs: string[];
  status: 'idle' | 'running' | 'completed' | 'failed';
  
  startExperiment: (name: string) => void;
  addLogLine: (line: string) => void;
  endExperiment: (status: 'completed' | 'failed') => void;
  clearLogs: () => void;
}

export const useExperimentStore = create<ExperimentState>((set) => ({
  activeExperiment: null,
  logs: [],
  status: 'idle',

  startExperiment: (name) => set({ activeExperiment: name, status: 'running', logs: [] }),
  addLogLine: (line) => set((state) => ({ logs: [...state.logs, line] })),
  endExperiment: (status) => set({ status, activeExperiment: null }),
  clearLogs: () => set({ logs: [] }),
}));
