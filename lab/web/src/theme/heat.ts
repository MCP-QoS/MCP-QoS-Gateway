// Token-backed heat ramp (consumed in inline style={{ color/fill }}); recolors per theme.
export const heatRamp = [
  'var(--border-strong)', // idle
  'var(--interactive)',   // green
  'var(--warning)',       // yellow
  'var(--hot)',           // orange
  'var(--danger)',        // red
];

// Returns a color from the heat ramp based on utilization [0, 1]
export function useHeat(utilization: number): string {
  if (utilization <= 0) return heatRamp[0];
  if (utilization >= 1) return heatRamp[4];
  
  const scaled = utilization * 4;
  const index = Math.floor(scaled);
  return heatRamp[index];
}
