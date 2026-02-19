"use client";

import {
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ResponsiveContainer,
} from "recharts";

interface CalibrationBin {
  predicted_mean: number;
  actual_mean: number;
  count: number;
}

interface CalibrationPlotProps {
  data?: CalibrationBin[];
}

export function CalibrationPlot({ data }: CalibrationPlotProps) {
  if (!data || data.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <h3 className="text-sm font-medium text-muted-foreground mb-2">Calibration Plot</h3>
        <p className="text-sm text-muted-foreground">No calibration data available</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">Calibration Plot</h3>
      <ResponsiveContainer width="100%" height={300}>
        <ScatterChart margin={{ top: 10, right: 10, bottom: 20, left: 20 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" />
          <XAxis
            type="number"
            dataKey="predicted_mean"
            domain={[0, 1]}
            name="Predicted"
            label={{ value: "Predicted Probability", position: "bottom", offset: 0 }}
          />
          <YAxis
            type="number"
            dataKey="actual_mean"
            domain={[0, 1]}
            name="Actual"
            label={{ value: "Actual Frequency", angle: -90, position: "left" }}
          />
          <Tooltip
            content={({ payload }) => {
              if (!payload || payload.length === 0) return null;
              const d = payload[0].payload as CalibrationBin;
              return (
                <div className="rounded bg-card border border-border p-2 text-xs">
                  <p>Predicted: {(d.predicted_mean * 100).toFixed(1)}%</p>
                  <p>Actual: {(d.actual_mean * 100).toFixed(1)}%</p>
                  <p>Count: {d.count}</p>
                </div>
              );
            }}
          />
          <ReferenceLine
            segment={[
              { x: 0, y: 0 },
              { x: 1, y: 1 },
            ]}
            stroke="hsl(var(--muted-foreground))"
            strokeDasharray="5 5"
          />
          <Scatter data={data} fill="hsl(var(--primary))" />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
