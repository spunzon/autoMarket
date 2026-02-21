"use client";

import { useMemo } from "react";
import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, CartesianGrid } from "recharts";
import type { FeatureRow } from "@/hooks/use-data-features";

interface Props {
  features: FeatureRow[];
  selectedFeature: string;
}

function computeStats(values: number[]) {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const n = sorted.length;
  const mean = values.reduce((a, b) => a + b, 0) / n;
  const median = n % 2 === 0 ? (sorted[n / 2 - 1] + sorted[n / 2]) / 2 : sorted[Math.floor(n / 2)];
  const variance = values.reduce((sum, v) => sum + (v - mean) ** 2, 0) / n;
  const std = Math.sqrt(variance);
  return { mean, median, std, min: sorted[0], max: sorted[n - 1], count: n };
}

function computeHistogram(values: number[], numBuckets = 20) {
  if (values.length === 0) return [];
  const min = Math.min(...values);
  const max = Math.max(...values);
  const size = (max - min) / numBuckets || 1;
  const buckets = Array(numBuckets).fill(0) as number[];
  for (const v of values) {
    const idx = Math.min(Math.floor((v - min) / size), numBuckets - 1);
    buckets[idx]++;
  }
  return buckets.map((count, i) => ({
    label: (min + i * size).toFixed(2),
    count,
  }));
}

export function FeatureDistribution({ features, selectedFeature }: Props) {
  const { histogram, stats } = useMemo(() => {
    const values = features
      .map((f) => f.feature_data[selectedFeature])
      .filter((v): v is number => v != null && !isNaN(v));
    return {
      histogram: computeHistogram(values),
      stats: computeStats(values),
    };
  }, [features, selectedFeature]);

  if (!stats) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No distribution data available</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h3 className="text-sm font-medium text-muted-foreground mb-4">
        Distribution — <span className="font-mono">{selectedFeature}</span>
      </h3>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={histogram} margin={{ top: 0, right: 4, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 9, fill: "var(--muted-foreground)" }}
                axisLine={false}
                tickLine={false}
                interval="preserveStartEnd"
              />
              <YAxis
                tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
                axisLine={false}
                tickLine={false}
                width={35}
              />
              <Bar dataKey="count" fill="var(--chart-2)" fillOpacity={0.7} radius={[2, 2, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="space-y-2 text-sm">
          {[
            ["Count", stats.count.toLocaleString()],
            ["Mean", stats.mean.toFixed(4)],
            ["Median", stats.median.toFixed(4)],
            ["Std Dev", stats.std.toFixed(4)],
            ["Min", stats.min.toFixed(4)],
            ["Max", stats.max.toFixed(4)],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between">
              <span className="text-xs text-muted-foreground">{label}</span>
              <span className="text-xs font-mono">{value}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
