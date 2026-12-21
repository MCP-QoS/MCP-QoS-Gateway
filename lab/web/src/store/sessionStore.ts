import { create } from 'zustand';
import { Tier, BackendId, ControlState } from '../types';

export interface SessionState {
  stackRunning: boolean;
  loadRunning: boolean;
  controllerRunning: boolean;
  
  desiredConfig: {
    qos_enabled: boolean;
    weights: Record<Tier, number>;
    caps: Record<BackendId, number>;
  };

  setStackRunning: (running: boolean) => void;
  setLoadRunning: (running: boolean) => void;
  setControllerRunning: (running: boolean) => void;
  setDesiredConfig: (config: Partial<SessionState['desiredConfig']>) => void;
}

export const useSessionStore = create<SessionState>((set) => ({
  stackRunning: false,
  loadRunning: false,
  controllerRunning: false,

  desiredConfig: {
    qos_enabled: false,
    weights: { interactive: 0, batch: 0, background: 0 },
    caps: {},
  },

  setStackRunning: (running) => set({ stackRunning: running }),
  setLoadRunning: (running) => set({ loadRunning: running }),
  setControllerRunning: (running) => set({ controllerRunning: running }),
  setDesiredConfig: (config) => set((state) => ({ desiredConfig: { ...state.desiredConfig, ...config } })),
}));
