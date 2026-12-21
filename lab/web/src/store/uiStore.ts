import { create } from 'zustand';

// Single theme: monochrome true-black dark. Kept as a one-value type so callers
// (and any future themes) still type-check.
export type Theme = 'dark';

export interface UIState {
  theme: Theme;
  activePage: string;
  inspectorTarget: string | null;
  drawerOpen: boolean;
  twinOptions: {
    showQueues: boolean;
    showHeat: boolean;
    showLabels: boolean;
  };

  setTheme: (theme: Theme) => void;
  setActivePage: (page: string) => void;
  setInspectorTarget: (target: string | null) => void;
  setDrawerOpen: (open: boolean) => void;
  toggleTwinOption: (option: keyof UIState['twinOptions']) => void;
}

export const useUIStore = create<UIState>((set) => ({
  theme: 'dark',
  activePage: 'dashboard',
  inspectorTarget: null,
  drawerOpen: false,
  twinOptions: {
    showQueues: true,
    showHeat: true,
    showLabels: true,
  },

  setTheme: (theme) => {
    document.documentElement.dataset.theme = theme;
    set({ theme });
  },
  setActivePage: (page) => set({ activePage: page }),
  setInspectorTarget: (target) => set({ inspectorTarget: target, drawerOpen: !!target }),
  setDrawerOpen: (open) => set({ drawerOpen: open }),
  toggleTwinOption: (option) => set((state) => ({ twinOptions: { ...state.twinOptions, [option]: !state.twinOptions[option] } })),
}));
