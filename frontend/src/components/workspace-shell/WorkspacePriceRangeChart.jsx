import React from 'react';
import { BarChart } from '@mui/x-charts/BarChart';

export default function WorkspacePriceRangeChart({ ranges, activeRange, onPriceRangeChange }) {
  return (
    <BarChart
      className="workspace-stats-bars"
      height={ranges.length * 29}
      margin={{ top: 0, bottom: 0, left: 0, right: 0 }}
      layout="horizontal"
      hideLegend
      disableKeyboardNavigation
      skipAnimation
      borderRadius={3}
      xAxis={[{ position: 'none', min: 0, max: Math.max(1, ...ranges.map(range => range.count)) }]}
      yAxis={[{
        position: 'none',
        scaleType: 'band',
        categoryGapRatio: 0.58,
        data: ranges.map(range => range.id),
        valueFormatter: id => ranges.find(range => range.id === id)?.description ?? id,
        colorMap: {
          type: 'ordinal',
          values: ranges.map(range => range.id),
          colors: ranges.map(range => activeRange === range.id ? '#003366' : '#8daecb'),
        },
      }]}
      series={[{ data: ranges.map(range => range.count), label: 'Editais' }]}
      onItemClick={(_event, { dataIndex }) => {
        const range = ranges[dataIndex];
        if (range?.count) onPriceRangeChange(range.id);
      }}
    />
  );
}
