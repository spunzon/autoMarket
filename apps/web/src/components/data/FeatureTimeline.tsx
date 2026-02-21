"use client";

import { useMemo } from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import type { FeatureRow } from "@/hooks/use-data-features";

interface Props {
  features: FeatureRow[];
  selectedFeature: string;
}

export function FeatureTimeline({ features, selectedFeature }: Props) {
  const chartData = useMemo(
    () =>
      features
        .map((f) => ({
          timestamp: f.timestamp,
          value: f.feature_data[selectedFeature] ?? null,
        }))
        .filter((d) => d.value !== null),
    [features, selectedFeature]
  );

  if (chartData.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">
          No data for feature &quot;{selectedFeature}&quot;
        </p>
      </div>
    );
  }

  const values = chartData.map((d) => d.value!);
  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const padding = (maxVal - minVal) * 0.1 || 0.1;

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">
        Timeline — <span className="font-mono">{selectedFeature}</span>
      </h3>
      <ResponsiveContainer width="100%" height={250}>
        <LineChart data={chartData} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis
            dataKey="timestamp"
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            axisLine={false}
            tickLine={false}
            interval="preserveStartEnd"
            tickFormatter={(v: string) =>
              new Date(v).toLocaleDateString([], { month: "short", day: "numeric" })
            }
          />
          <YAxis
            domain={[minVal - padding, maxVal + padding]}
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(v: number) => v.toFixed(2)}
            width={55}
          />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof chartData)[0];
              return (
                <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                  <p className="text-muted-foreground">
                    {new Date(d.timestamp).toLocaleString()}
                  </p>
                  <p className="font-mono font-medium">{d.value?.toFixed(6)}</p>
                </div>
              );
            }}
          />
          <Line
            type="monotone"
            dataKey="value"
            stroke="var(--chart-2)"
            strokeWidth={1.5}
            dot={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
