import React, { useEffect, useRef } from 'react';
import * as echarts from 'echarts';

interface EChartProps {
  options: echarts.EChartsOption;
  style?: React.CSSProperties;
  className?: string;
}

export function EChart({ options, style, className }: EChartProps) {
  const chartRef = useRef<HTMLDivElement>(null);
  const chartInstance = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (chartRef.current) {
      chartInstance.current = echarts.init(chartRef.current, 'dark', {
        renderer: 'svg',
      });
    }

    const handleResize = () => {
      chartInstance.current?.resize();
    };

    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      chartInstance.current?.dispose();
    };
  }, []);

  useEffect(() => {
    if (chartInstance.current) {
      chartInstance.current.setOption(options, true);
    }
  }, [options]);

  return (
    <div
      ref={chartRef}
      style={{ width: '100%', height: '300px', ...style }}
      className={className}
    />
  );
}
