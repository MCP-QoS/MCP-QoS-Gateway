import { Tier } from '../types';

// Token-backed so tiers recolor with the theme (consumed in inline style={{ color }}).
export const tierColors: Record<Tier, string> = {
  interactive: 'var(--interactive)',
  batch: 'var(--batch)',
  background: 'var(--background-tier)',
};

export const accentColor = 'var(--controller)';
