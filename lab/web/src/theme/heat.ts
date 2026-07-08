export const heatRamp = [
  '#33475a', // idle
  '#4ee39b', // green
  '#ffc24b', // yellow
  '#ff8a3d', // orange
  '#ff5d5d', // red
];

// Returns a color from the heat ramp based on utilization [0, 1]
export function useHeat(utilization: number): string {
  if (utilization <= 0) return heatRamp[0];
  if (utilization >= 1) return heatRamp[4];
  
  const scaled = utilization * 4;
  const index = Math.floor(scaled);
  return heatRamp[index];
}
